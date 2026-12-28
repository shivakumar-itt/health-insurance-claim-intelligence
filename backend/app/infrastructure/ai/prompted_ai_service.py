"""``AIService`` implementation shared by every provider: template -> model -> text or JSON.

Provider specifics (URL, key, model, extra options) live in the provider adapters
(``openrouter_service.py``, ``huggingface_service.py``); swapping providers is a settings change.
The model only reads, explains and drafts; the caller validates the JSON against a Pydantic model.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from typing import Final, Protocol

from app.core.errors import InvalidModelOutputError
from app.core.logging import CONTEXT_KEY
from app.domain.enums import PromptName
from app.infrastructure.ai.prompt_loader import PromptLoader, RenderedPrompt
from app.infrastructure.ai.response_cache import ResponseCache, cache_key

logger = logging.getLogger(__name__)

# Some models wrap JSON in a Markdown code fence even when asked not to.
_CODE_FENCE: Final = re.compile(r"^```(?:json)?\s*(?P<body>.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class ChatClient(Protocol):
    @property
    def identity(self) -> str: ...

    def request_body(self, prompt: RenderedPrompt, *, json_output: bool) -> dict[str, object]: ...

    def complete(self, prompt: RenderedPrompt, *, json_output: bool) -> str: ...


def parse_json_object(text: str, prompt: PromptName) -> dict[str, object]:
    fenced = _CODE_FENCE.match(text.strip())
    body = fenced["body"] if fenced else text.strip()
    try:
        parsed: object = json.loads(body)
    except json.JSONDecodeError as exc:
        msg = f"The model's answer for '{prompt}' is not valid JSON"
        raise InvalidModelOutputError(msg) from exc
    if not isinstance(parsed, dict):
        msg = f"The model's answer for '{prompt}' is JSON but not an object"
        raise InvalidModelOutputError(msg)
    return parsed


class PromptedAIService:
    def __init__(
        self, prompts: PromptLoader, client: ChatClient, cache: ResponseCache | None
    ) -> None:
        self._prompts = prompts
        self._client = client
        self._cache = cache

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        text = self._complete(prompt, variables, json_output=True)
        return parse_json_object(text, prompt)

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        return self._complete(prompt, variables, json_output=False)

    def _complete(
        self, name: PromptName, variables: Mapping[str, str], *, json_output: bool
    ) -> str:
        rendered = self._prompts.render(name, variables)
        if self._cache is None:
            return self._client.complete(rendered, json_output=json_output)
        key = cache_key(
            {
                "client": self._client.identity,
                "body": self._client.request_body(rendered, json_output=json_output),
            }
        )
        cached = self._cache.get(key)
        if cached is not None:
            logger.info("Language model cache hit", extra={CONTEXT_KEY: {"prompt": name.value}})
            return cached
        answer = self._client.complete(rendered, json_output=json_output)
        if json_output:
            parse_json_object(answer, name)  # never cache an answer the caller cannot use
        self._cache.put(key, answer)
        return answer
