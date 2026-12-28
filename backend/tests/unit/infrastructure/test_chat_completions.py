"""The OpenAI-compatible client, against an in-process mock transport (no network)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http import HTTPStatus

import httpx
import pytest

from app.core.errors import (
    AICreditsExhaustedError,
    AIDailyLimitError,
    ConfigurationError,
    ErrorCode,
    ExternalServiceError,
    InvalidModelOutputError,
    RateLimitedError,
)
from app.core.logging import CONTEXT_KEY
from app.domain.enums import PromptName
from app.infrastructure.ai.chat_completions import (
    MAX_BACKOFF_SECONDS,
    ChatCompletionsClient,
    ChatEndpoint,
    ChatOptions,
)
from app.infrastructure.ai.prompt_loader import RenderedPrompt

API_KEY = "synthetic-test-key"  # not a real credential
ENDPOINT = ChatEndpoint(
    provider="testprovider",
    base_url="https://llm.invalid/v1",
    api_key=API_KEY,
    model="test/model",
    extra_body={"provider": {"data_collection": "deny"}},
)
OPTIONS = ChatOptions(
    temperature=0.0,
    max_output_tokens=100,
    timeout_seconds=5,
    max_retries=2,
    retry_backoff_seconds=1,
    request_json_mode=True,
)
PROMPT = RenderedPrompt(name=PromptName.VERIFY_FINDING, system="sys text", user="user text")

Handler = Callable[[httpx.Request], httpx.Response]


def _answer(content: str | None, finish_reason: str = "stop") -> httpx.Response:
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}
    return httpx.Response(HTTPStatus.OK, json=body)


class Recorder:
    def __init__(self, responses: list[httpx.Response | Exception]) -> None:
        self._responses: Iterator[httpx.Response | Exception] = iter(responses)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = next(self._responses)
        if isinstance(item, Exception):
            raise item
        return item

    def client(self, options: ChatOptions = OPTIONS) -> ChatCompletionsClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handle))
        return ChatCompletionsClient(ENDPOINT, options, http, sleep=self.sleeps.append)


def test_sends_openai_compatible_request() -> None:
    recorder = Recorder([_answer('{"ok": true}')])
    assert recorder.client().complete(PROMPT, json_output=True) == '{"ok": true}'
    request = recorder.requests[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://llm.invalid/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {API_KEY}"
    assert body["model"] == "test/model"
    assert body["messages"] == [
        {"role": "system", "content": "sys text"},
        {"role": "user", "content": "user text"},
    ]
    assert body["temperature"] == 0.0
    assert body["max_tokens"] == OPTIONS.max_output_tokens
    assert body["response_format"] == {"type": "json_object"}
    assert body["provider"] == {"data_collection": "deny"}


def test_text_requests_send_no_response_format() -> None:
    client = Recorder([]).client()
    assert "response_format" not in client.request_body(PROMPT, json_output=False)


def test_json_mode_can_be_switched_off() -> None:
    client = Recorder([]).client(replace(OPTIONS, request_json_mode=False))
    assert "response_format" not in client.request_body(PROMPT, json_output=True)


def test_api_key_is_not_in_repr() -> None:
    assert API_KEY not in repr(ENDPOINT)


def test_identity_names_provider_and_model() -> None:
    assert Recorder([]).client().identity == "testprovider:test/model"


@pytest.mark.parametrize(
    "transient",
    [
        httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE),
        httpx.Response(HTTPStatus.TOO_MANY_REQUESTS),
        httpx.ConnectTimeout("timed out"),
    ],
)
def test_transient_failures_are_retried(transient: httpx.Response | Exception) -> None:
    recorder = Recorder([transient, _answer("fine")])
    assert recorder.client().complete(PROMPT, json_output=False) == "fine"
    assert len(recorder.requests) == 2
    assert len(recorder.sleeps) == 1


def test_backoff_grows_and_is_capped() -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.BAD_GATEWAY)] * 3)
    with pytest.raises(ExternalServiceError):
        recorder.client().complete(PROMPT, json_output=False)
    first, second = recorder.sleeps
    assert 1 <= first < 2  # base delay plus up to 25 % jitter
    assert 2 <= second < 3
    assert all(delay <= MAX_BACKOFF_SECONDS for delay in recorder.sleeps)


def test_retry_after_header_is_honoured() -> None:
    limited = httpx.Response(HTTPStatus.TOO_MANY_REQUESTS, headers={"Retry-After": "7"})
    recorder = Recorder([limited, _answer("ok")])
    recorder.client().complete(PROMPT, json_output=False)
    assert recorder.sleeps == [7.0]


def test_rate_limit_after_all_retries_is_reported_as_rate_limited() -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.TOO_MANY_REQUESTS)] * 3)
    with pytest.raises(RateLimitedError):
        recorder.client().complete(PROMPT, json_output=False)
    assert len(recorder.requests) == OPTIONS.max_retries + 1


def test_connection_failure_after_all_retries_is_unavailable() -> None:
    recorder = Recorder([httpx.ConnectError("down")] * 3)
    with pytest.raises(ExternalServiceError, match="unavailable"):
        recorder.client().complete(PROMPT, json_output=False)


@pytest.mark.parametrize("status", [HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN])
def test_rejected_key_is_a_configuration_error_and_not_retried(status: HTTPStatus) -> None:
    recorder = Recorder([httpx.Response(status)])
    with pytest.raises(ConfigurationError, match="API key"):
        recorder.client().complete(PROMPT, json_output=False)
    assert len(recorder.requests) == 1


def test_bad_request_is_not_retried() -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.BAD_REQUEST, json={"error": "x"})])
    with pytest.raises(ExternalServiceError, match="refused"):
        recorder.client().complete(PROMPT, json_output=False)
    assert len(recorder.requests) == 1


def test_no_credit_left_has_its_own_error_code_and_is_not_retried() -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.PAYMENT_REQUIRED, json={"error": "x"})])
    with pytest.raises(AICreditsExhaustedError, match="credit") as caught:
        recorder.client().complete(PROMPT, json_output=False)
    assert caught.value.code is ErrorCode.AI_CREDITS_EXHAUSTED
    assert isinstance(caught.value, ExternalServiceError)  # callers that degrade still do
    assert len(recorder.requests) == 1


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(HTTPStatus.OK, content=b"not json"), "unexpected response"),
        (httpx.Response(HTTPStatus.OK, json={"choices": []}), "no answer"),
        (_answer(None), "empty answer"),
        (_answer("   "), "empty answer"),
        (_answer('{"cut', finish_reason="length"), "cut off"),
    ],
)
def test_unusable_answers_are_invalid_model_output(response: httpx.Response, message: str) -> None:
    with pytest.raises(InvalidModelOutputError, match=message):
        Recorder([response]).client().complete(PROMPT, json_output=True)


def test_error_messages_never_contain_prompt_text() -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.BAD_REQUEST)])
    with pytest.raises(ExternalServiceError) as caught:
        recorder.client().complete(PROMPT, json_output=False)
    assert "user text" not in str(caught.value)
    assert "sys text" not in str(caught.value)


def _context(caplog: pytest.LogCaptureFixture, message: str) -> dict[str, object]:
    [record] = [r for r in caplog.records if r.getMessage() == message]
    context = getattr(record, CONTEXT_KEY)
    assert isinstance(context, dict)
    return context


def test_each_call_is_logged_with_its_status_in_the_context(
    caplog: pytest.LogCaptureFixture,
) -> None:
    recorder = Recorder([httpx.Response(HTTPStatus.PAYMENT_REQUIRED, json={"error": "credits"})])
    with caplog.at_level(logging.INFO), pytest.raises(ExternalServiceError):
        recorder.client().complete(PROMPT, json_output=True)
    context = _context(caplog, "Language model call")
    assert context["status"] == HTTPStatus.PAYMENT_REQUIRED
    assert context["provider"] == "testprovider"
    assert context["model"] == "test/model"
    assert context["prompt"] == PromptName.VERIFY_FINDING.value
    assert context["attempt"] == 1
    assert "credits" not in caplog.text  # provider response bodies are not logged


def test_giving_up_after_retries_is_logged_with_the_last_status(
    caplog: pytest.LogCaptureFixture,
) -> None:
    busy = httpx.Response(HTTPStatus.SERVICE_UNAVAILABLE)
    recorder = Recorder([busy, busy, busy])
    with caplog.at_level(logging.WARNING), pytest.raises(ExternalServiceError):
        recorder.client().complete(PROMPT, json_output=True)
    context = _context(caplog, "Language model unavailable after retries")
    assert context["status"] == HTTPStatus.SERVICE_UNAVAILABLE


# ---------------------------------------------------------------- backup models, daily limit

NOW = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)


def _limited_until(reset: datetime | str) -> httpx.Response:
    value = reset if isinstance(reset, str) else str(int(reset.timestamp() * 1000))
    return httpx.Response(HTTPStatus.TOO_MANY_REQUESTS, headers={"X-RateLimit-Reset": value})


def _client(recorder: Recorder, endpoint: ChatEndpoint = ENDPOINT) -> ChatCompletionsClient:
    http = httpx.Client(transport=httpx.MockTransport(recorder.handle))
    return ChatCompletionsClient(
        endpoint, OPTIONS, http, sleep=recorder.sleeps.append, now=lambda: NOW
    )


def test_backup_models_are_sent_after_the_first_choice() -> None:
    recorder = Recorder([_answer("ok")])
    endpoint = replace(ENDPOINT, fallback_models=("test/backup", "test/other"))
    _client(recorder, endpoint).complete(PROMPT, json_output=False)
    sent = json.loads(recorder.requests[0].content)
    assert sent["model"] == "test/model"
    assert sent["models"] == ["test/backup", "test/other"]


def test_no_backup_models_are_sent_when_none_are_set() -> None:
    recorder = Recorder([_answer("ok")])
    _client(recorder).complete(PROMPT, json_output=False)
    assert "models" not in json.loads(recorder.requests[0].content)


def test_backup_models_do_not_change_what_a_stored_answer_is_found_by() -> None:
    with_backup = replace(ENDPOINT, fallback_models=("test/backup",))
    first, second = _client(Recorder([])), _client(Recorder([]), with_backup)
    assert first.identity == second.identity
    assert first.request_body(PROMPT, json_output=True) == second.request_body(
        PROMPT, json_output=True
    )


def test_the_model_that_answered_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    body = {
        "model": "test/backup",
        "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
    }
    recorder = Recorder([httpx.Response(HTTPStatus.OK, json=body)])
    with caplog.at_level(logging.INFO):
        _client(recorder).complete(PROMPT, json_output=False)
    (record,) = [r for r in caplog.records if r.message == "Language model answered"]
    assert getattr(record, CONTEXT_KEY)["answered_by"] == "test/backup"


def test_daily_limit_is_reported_at_once_with_the_time_it_ends() -> None:
    reset = NOW + timedelta(hours=16)
    recorder = Recorder([_limited_until(reset)])
    with pytest.raises(AIDailyLimitError) as caught:
        _client(recorder).complete(PROMPT, json_output=False)
    assert caught.value.retry_at == reset
    assert recorder.sleeps == []


def test_a_long_wait_asked_for_in_seconds_is_a_daily_limit() -> None:
    limited = httpx.Response(HTTPStatus.TOO_MANY_REQUESTS, headers={"Retry-After": "3600"})
    recorder = Recorder([limited])
    with pytest.raises(AIDailyLimitError) as caught:
        _client(recorder).complete(PROMPT, json_output=False)
    assert caught.value.retry_at == NOW + timedelta(hours=1)
    assert recorder.sleeps == []


@pytest.mark.parametrize("wait", ["40", "inf", "nan", "9" * 30])
def test_a_short_or_impossible_wait_in_seconds_is_retried(wait: str) -> None:
    limited = httpx.Response(HTTPStatus.TOO_MANY_REQUESTS, headers={"Retry-After": wait})
    recorder = Recorder([limited, _answer("ok")])
    assert _client(recorder).complete(PROMPT, json_output=False) == "ok"


@pytest.mark.parametrize(
    "reset", [NOW + timedelta(seconds=40), NOW - timedelta(minutes=5), "", "soon", "9" * 30]
)
def test_a_short_or_unclear_limit_is_retried(reset: datetime | str) -> None:
    recorder = Recorder([_limited_until(reset), _answer("ok")])
    assert _client(recorder).complete(PROMPT, json_output=False) == "ok"
