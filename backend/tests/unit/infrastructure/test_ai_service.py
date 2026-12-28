"""PromptedAIService, the response cache and the provider adapters (no network)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.container import ENDPOINT_BY_PROVIDER
from app.core.errors import ConfigurationError, InvalidModelOutputError
from app.core.settings import AIProvider, Settings
from app.domain.enums import PromptName
from app.infrastructure.ai.chat_completions import ChatEndpoint
from app.infrastructure.ai.groq_service import groq_endpoint
from app.infrastructure.ai.huggingface_service import huggingface_endpoint
from app.infrastructure.ai.openrouter_service import openrouter_endpoint
from app.infrastructure.ai.prompt_loader import PromptLoader, RenderedPrompt
from app.infrastructure.ai.prompted_ai_service import PromptedAIService, parse_json_object
from app.infrastructure.ai.response_cache import FileResponseCache, cache_key

VERIFY_VALUES = {
    "statement": "synthetic statement",
    "evidence_source": "Policy page 3",
    "evidence_text": "synthetic evidence",
}
SYNTHETIC_KEY = SecretStr("synthetic-test-key")  # not a real credential


class FakeChatClient:
    def __init__(self, answers: list[str]) -> None:
        self._answers = iter(answers)
        self.calls: list[tuple[RenderedPrompt, bool]] = []

    @property
    def identity(self) -> str:
        return "fake:model"

    def request_body(self, prompt: RenderedPrompt, *, json_output: bool) -> dict[str, object]:
        return {"system": prompt.system, "user": prompt.user, "json": json_output}

    def complete(self, prompt: RenderedPrompt, *, json_output: bool) -> str:
        self.calls.append((prompt, json_output))
        return next(self._answers)


@pytest.fixture
def prompts(settings: Settings) -> PromptLoader:
    return PromptLoader(settings.prompts_dir)


def _service(
    prompts: PromptLoader, answers: list[str], cache_dir: Path | None = None
) -> tuple[PromptedAIService, FakeChatClient]:
    client = FakeChatClient(answers)
    cache = None if cache_dir is None else FileResponseCache(cache_dir)
    return PromptedAIService(prompts, client, cache), client


# ---------------------------------------------------------------- JSON parsing


@pytest.mark.parametrize(
    "text",
    ['{"supported": true}', '```json\n{"supported": true}\n```', '```\n{"supported": true}\n```'],
)
def test_json_object_is_parsed_with_or_without_code_fence(text: str) -> None:
    assert parse_json_object(text, PromptName.VERIFY_FINDING) == {"supported": True}


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '"just a string"', "{broken"])
def test_non_object_answers_are_rejected(text: str) -> None:
    with pytest.raises(InvalidModelOutputError):
        parse_json_object(text, PromptName.VERIFY_FINDING)


# ---------------------------------------------------------------- service


def test_generate_json_renders_template_and_asks_for_json(prompts: PromptLoader) -> None:
    service, client = _service(prompts, ['{"supported": false}'])
    assert service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES) == {"supported": False}
    prompt, json_output = client.calls[0]
    assert json_output is True
    assert "synthetic statement" in prompt.user


def test_generate_text_returns_plain_text(prompts: PromptLoader) -> None:
    service, client = _service(prompts, ["Dear Sir or Madam"])
    values = {"insurer_reason": "reason", "grounds": "- ground (policy page 2)"}
    assert service.generate_text(PromptName.DRAFT_GRIEVANCE, values) == "Dear Sir or Madam"
    assert client.calls[0][1] is False


def test_identical_requests_are_served_from_cache(prompts: PromptLoader, tmp_path: Path) -> None:
    service, client = _service(prompts, ['{"supported": true}'], cache_dir=tmp_path)
    first = service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES)
    second = service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES)
    assert first == second
    assert len(client.calls) == 1


def test_different_inputs_miss_the_cache(prompts: PromptLoader, tmp_path: Path) -> None:
    service, client = _service(prompts, ['{"a": 1}', '{"a": 2}'], cache_dir=tmp_path)
    service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES)
    service.generate_json(PromptName.VERIFY_FINDING, {**VERIFY_VALUES, "statement": "other"})
    assert len(client.calls) == 2


def test_invalid_json_is_never_cached(prompts: PromptLoader, tmp_path: Path) -> None:
    service, client = _service(prompts, ["oops", '{"ok": true}'], cache_dir=tmp_path)
    with pytest.raises(InvalidModelOutputError):
        service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES)
    assert service.generate_json(PromptName.VERIFY_FINDING, VERIFY_VALUES) == {"ok": True}
    assert len(client.calls) == 2


# ---------------------------------------------------------------- cache


def test_cache_round_trip_and_miss(tmp_path: Path) -> None:
    cache = FileResponseCache(tmp_path / "nested")
    key = cache_key({"a": 1})
    assert cache.get(key) is None
    cache.put(key, "answer ₹ text")
    assert cache.get(key) == "answer ₹ text"


def test_cache_key_ignores_dict_order_but_not_values() -> None:
    assert cache_key({"a": 1, "b": 2}) == cache_key({"b": 2, "a": 1})
    assert cache_key({"a": 1}) != cache_key({"a": 2})


@pytest.mark.parametrize("key", ["../escape", "a/b", "", "a.b"])
def test_cache_refuses_keys_that_could_name_a_path(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError, match="alphanumeric"):
        FileResponseCache(tmp_path).get(key)


# ---------------------------------------------------------------- providers


def test_every_provider_has_an_adapter() -> None:
    assert set(ENDPOINT_BY_PROVIDER) == set(AIProvider)


@pytest.mark.parametrize("endpoint", [openrouter_endpoint, huggingface_endpoint, groq_endpoint])
def test_provider_without_key_or_model_is_a_configuration_error(
    settings: Settings, endpoint: Callable[[Settings], ChatEndpoint]
) -> None:
    unconfigured = settings.model_copy(
        update={
            "openrouter_api_key": None,
            "openrouter_model": None,
            "huggingface_api_key": None,
            "huggingface_model": None,
            "groq_api_key": None,
            "groq_model": None,
        }
    )
    with pytest.raises(ConfigurationError, match="API_KEY"):
        endpoint(unconfigured)


def test_openrouter_denies_data_collection_when_configured(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "openrouter_api_key": SYNTHETIC_KEY,
            "openrouter_model": "vendor/model",
            "openrouter_deny_data_collection": True,
        }
    )
    endpoint = openrouter_endpoint(configured)
    assert endpoint.extra_body == {"provider": {"data_collection": "deny"}}
    assert endpoint.model == "vendor/model"
    allowed = openrouter_endpoint(
        configured.model_copy(update={"openrouter_deny_data_collection": False})
    )
    assert allowed.extra_body == {}


def test_huggingface_endpoint_uses_its_own_settings(settings: Settings) -> None:
    configured = settings.model_copy(
        update={"huggingface_api_key": SYNTHETIC_KEY, "huggingface_model": "org/model"}
    )
    endpoint = huggingface_endpoint(configured)
    assert endpoint.provider == "huggingface"
    assert endpoint.base_url == str(settings.huggingface_base_url)
    assert endpoint.extra_body == {}


@pytest.mark.parametrize(
    ("effort", "extra_body"), [(None, {}), ("low", {"reasoning_effort": "low"})]
)
def test_groq_endpoint_uses_its_own_settings(
    settings: Settings, effort: str | None, extra_body: dict[str, object]
) -> None:
    configured = settings.model_copy(
        update={
            "groq_api_key": SYNTHETIC_KEY,
            "groq_model": "org/model",
            "groq_reasoning_effort": effort,
        }
    )
    endpoint = groq_endpoint(configured)
    assert endpoint.provider == "groq"
    assert endpoint.base_url == str(settings.groq_base_url)
    assert endpoint.model == "org/model"
    assert endpoint.extra_body == extra_body


def test_openrouter_backup_models_come_from_the_settings(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "openrouter_api_key": SYNTHETIC_KEY,
            "openrouter_model": "vendor/model",
            "openrouter_fallback_models": ["vendor/backup"],
        }
    )
    assert openrouter_endpoint(configured).fallback_models == ("vendor/backup",)
