"""HTTP client for OpenAI-compatible ``/chat/completions`` endpoints.

OpenRouter, Hugging Face Inference Providers and Groq expose this API, so the transport, retry and
error handling live here once; each provider adapter only supplies a ``ChatEndpoint``.

Prompt text and model output are never logged: only provider, model, status codes and timings.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from types import MappingProxyType
from typing import Final

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.errors import (
    AICreditsExhaustedError,
    AIDailyLimitError,
    ConfigurationError,
    ExternalServiceError,
    InvalidModelOutputError,
    RateLimitedError,
)
from app.core.logging import CONTEXT_KEY
from app.infrastructure.ai.prompt_loader import RenderedPrompt

logger = logging.getLogger(__name__)

COMPLETIONS_PATH: Final = "/chat/completions"
SYSTEM_ROLE: Final = "system"
USER_ROLE: Final = "user"
JSON_RESPONSE_FORMAT: Final = MappingProxyType({"type": "json_object"})
TRUNCATED_FINISH_REASON: Final = "length"
RETRY_AFTER_HEADER: Final = "Retry-After"
LIMIT_RESET_HEADER: Final = "X-RateLimit-Reset"  # epoch milliseconds
# A limit that ends later than this is a daily one: waiting and retrying cannot help.
LONGEST_SHORT_LIMIT: Final = timedelta(minutes=2)
BACKOFF_BASE: Final = 2.0
JITTER_FRACTION: Final = 0.25
MAX_BACKOFF_SECONDS: Final = 30.0

RETRYABLE_STATUSES: Final = frozenset(
    {
        HTTPStatus.TOO_MANY_REQUESTS,
        HTTPStatus.INTERNAL_SERVER_ERROR,
        HTTPStatus.BAD_GATEWAY,
        HTTPStatus.SERVICE_UNAVAILABLE,
        HTTPStatus.GATEWAY_TIMEOUT,
    }
)
AUTH_STATUSES: Final = frozenset({HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})


@dataclass(frozen=True, slots=True)
class ChatEndpoint:
    """Where and how to reach one provider. ``extra_body`` holds provider-specific options.

    The provider itself tries ``fallback_models``, in order, when ``model`` fails.
    """

    provider: str
    base_url: str
    api_key: str = field(repr=False)
    model: str
    extra_body: Mapping[str, object] = field(default_factory=dict)
    fallback_models: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChatOptions:
    temperature: float
    max_output_tokens: int
    timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float
    request_json_mode: bool


# ---------------------------------------------------------------- response shape


class _Message(BaseModel):
    model_config = ConfigDict(extra="ignore")
    content: str | None = None


class _Choice(BaseModel):
    model_config = ConfigDict(extra="ignore")
    message: _Message
    finish_reason: str | None = None


class _Completion(BaseModel):
    model_config = ConfigDict(extra="ignore")
    choices: list[_Choice]
    model: str | None = None


# ---------------------------------------------------------------- client


Sleep = Callable[[float], None]
Now = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ChatCompletionsClient:
    """Sends one rendered prompt and returns the model's text answer."""

    def __init__(
        self,
        endpoint: ChatEndpoint,
        options: ChatOptions,
        http_client: httpx.Client,
        sleep: Sleep = time.sleep,
        now: Now = _utc_now,
    ) -> None:
        self._endpoint = endpoint
        self._options = options
        self._http = http_client
        self._sleep = sleep
        self._now = now

    @property
    def identity(self) -> str:
        """Provider and first-choice model: part of the response-cache key."""
        return f"{self._endpoint.provider}:{self._endpoint.model}"

    def request_body(self, prompt: RenderedPrompt, *, json_output: bool) -> dict[str, object]:
        """The request, without the backup models: changing them keeps the cached answers."""
        body: dict[str, object] = {
            **self._endpoint.extra_body,
            "model": self._endpoint.model,
            "messages": [
                {"role": SYSTEM_ROLE, "content": prompt.system},
                {"role": USER_ROLE, "content": prompt.user},
            ],
            "temperature": self._options.temperature,
            "max_tokens": self._options.max_output_tokens,
        }
        if json_output and self._options.request_json_mode:
            body["response_format"] = dict(JSON_RESPONSE_FORMAT)
        return body

    def complete(self, prompt: RenderedPrompt, *, json_output: bool) -> str:
        body = self.request_body(prompt, json_output=json_output)
        if self._endpoint.fallback_models:
            body["models"] = list(self._endpoint.fallback_models)
        response = self._post_with_retries(prompt, body)
        return self._read_content(prompt, response)

    # ------------------------------------------------------------ transport

    def _post_with_retries(self, prompt: RenderedPrompt, body: dict[str, object]) -> httpx.Response:
        url = self._endpoint.base_url.rstrip("/") + COMPLETIONS_PATH
        headers = {"Authorization": f"Bearer {self._endpoint.api_key}"}
        attempts = self._options.max_retries + 1
        for attempt in range(attempts):
            started = time.monotonic()
            retry_after: float | None = None
            try:
                response = self._http.post(
                    url, json=body, headers=headers, timeout=self._options.timeout_seconds
                )
            except httpx.TransportError as exc:  # timeouts, connection errors
                failure: Exception = exc
                status = None
            else:
                status = response.status_code
                self._log(prompt, attempt, status, started)
                if status not in RETRYABLE_STATUSES:
                    return self._raise_for_status(response)
                failure = ExternalServiceError(f"{self._endpoint.provider} returned {status}")
                self._stop_at_daily_limit(response)
                retry_after = _retry_after_seconds(response)
            if attempt + 1 < attempts:
                self._sleep(self._backoff(attempt, retry_after))
        raise self._unavailable(prompt, status) from failure

    def _raise_for_status(self, response: httpx.Response) -> httpx.Response:
        status = response.status_code
        if status in AUTH_STATUSES:
            msg = f"{self._endpoint.provider} rejected the API key (HTTP {status})"
            raise ConfigurationError(msg)
        if status == HTTPStatus.PAYMENT_REQUIRED:
            msg = f"{self._endpoint.provider} account has no credit left (HTTP {status})"
            raise AICreditsExhaustedError(msg)
        if status >= HTTPStatus.BAD_REQUEST:
            msg = f"{self._endpoint.provider} refused the request (HTTP {status})"
            raise ExternalServiceError(msg)
        return response

    def _stop_at_daily_limit(self, response: httpx.Response) -> None:
        reset = _limit_reset(response, self._now())
        if response.status_code != HTTPStatus.TOO_MANY_REQUESTS or reset is None:
            return
        if reset - self._now() > LONGEST_SHORT_LIMIT:
            provider = self._endpoint.provider
            logger.warning(
                "Language model daily limit reached",
                extra={CONTEXT_KEY: {"provider": provider, "until": reset.isoformat()}},
            )
            msg = f"{provider} accepts no more requests until {reset:%Y-%m-%d %H:%M} UTC"
            raise AIDailyLimitError(msg, retry_at=reset)

    def _unavailable(self, prompt: RenderedPrompt, status: int | None) -> ExternalServiceError:
        provider = self._endpoint.provider
        logger.warning(
            "Language model unavailable after retries",
            extra={
                CONTEXT_KEY: {"provider": provider, "prompt": prompt.name.value, "status": status}
            },
        )
        if status == HTTPStatus.TOO_MANY_REQUESTS:
            return RateLimitedError(f"{provider} rate limit reached; try again later")
        return ExternalServiceError(f"{provider} is unavailable; try again later")

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, MAX_BACKOFF_SECONDS)
        delay = self._options.retry_backoff_seconds * BACKOFF_BASE**attempt
        # Jitter spreads retries out; not security-relevant, so `random` is fine here.
        jitter = random.uniform(0, delay * JITTER_FRACTION)  # noqa: S311
        return min(delay + jitter, MAX_BACKOFF_SECONDS)

    def _log(self, prompt: RenderedPrompt, attempt: int, status: int, started: float) -> None:
        logger.info(
            "Language model call",
            extra={
                CONTEXT_KEY: {
                    "provider": self._endpoint.provider,
                    "model": self._endpoint.model,
                    "prompt": prompt.name.value,
                    "attempt": attempt + 1,
                    "status": status,
                    "duration_ms": round((time.monotonic() - started) * 1000),
                }
            },
        )

    # ------------------------------------------------------------ response

    def _read_content(self, prompt: RenderedPrompt, response: httpx.Response) -> str:
        provider = self._endpoint.provider
        try:
            completion = _Completion.model_validate_json(response.content)
        except ValidationError as exc:
            msg = f"{provider} returned an unexpected response for '{prompt.name}'"
            raise InvalidModelOutputError(msg) from exc
        logger.info(
            "Language model answered",
            extra={
                CONTEXT_KEY: {
                    "provider": provider,
                    "prompt": prompt.name.value,
                    "asked": self._endpoint.model,
                    "answered_by": completion.model,
                }
            },
        )
        if not completion.choices:
            msg = f"{provider} returned no answer for '{prompt.name}'"
            raise InvalidModelOutputError(msg)
        choice = completion.choices[0]
        if choice.finish_reason == TRUNCATED_FINISH_REASON:
            msg = f"The answer for '{prompt.name}' was cut off; raise AI_MAX_OUTPUT_TOKENS"
            raise InvalidModelOutputError(msg)
        content = (choice.message.content or "").strip()
        if not content:
            msg = f"{provider} returned an empty answer for '{prompt.name}'"
            raise InvalidModelOutputError(msg)
        return content


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """``Retry-After`` in seconds, if the provider sent one (HTTP-date form is ignored)."""
    raw = response.headers.get(RETRY_AFTER_HEADER)
    if raw is None:
        return None
    try:
        seconds = float(raw)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def _limit_reset(response: httpx.Response, now: datetime) -> datetime | None:
    """When the provider's limit ends, if it says so in a form that is understood.

    OpenRouter sends the moment itself; Groq only sends the seconds to wait (``Retry-After``).
    """
    raw = response.headers.get(LIMIT_RESET_HEADER, "")
    try:
        return datetime.fromtimestamp(int(raw) / 1000, tz=UTC)
    except (ValueError, OverflowError, OSError):
        wait = _retry_after_seconds(response)
    try:
        return None if wait is None else now + timedelta(seconds=wait)
    except (ValueError, OverflowError):
        return None
