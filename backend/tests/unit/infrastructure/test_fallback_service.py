"""The next model answers when one is at its limit or fails."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from app.core.errors import (
    AIDailyLimitError,
    ConfigurationError,
    ExternalServiceError,
    RateLimitedError,
)
from app.domain.enums import PromptName
from app.infrastructure.ai.fallback_service import FallbackAIService

PROMPT = PromptName.ANSWER_PLAN_QUESTION
DAILY = AIDailyLimitError("daily", retry_at=datetime(2026, 1, 2, tzinfo=UTC))


class _Service:
    def __init__(self, result: str | Exception) -> None:
        self._result = result
        self.calls = 0

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        return {"text": self.generate_text(prompt, variables)}

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        self.calls += 1
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


def test_the_backup_is_not_asked_if_the_first_model_answers() -> None:
    first, backup = _Service("first"), _Service("backup")
    assert FallbackAIService([first, backup]).generate_text(PROMPT, {}) == "first"
    assert backup.calls == 0


@pytest.mark.parametrize("error", [RateLimitedError("busy"), DAILY, ExternalServiceError("down")])
def test_the_backup_answers_if_the_first_model_cannot(error: Exception) -> None:
    service = FallbackAIService([_Service(error), _Service("backup")])
    assert service.generate_json(PROMPT, {}) == {"text": "backup"}


def test_a_wrong_setup_is_not_hidden_by_the_backup() -> None:
    service = FallbackAIService([_Service(ConfigurationError("no key")), _Service("backup")])
    with pytest.raises(ConfigurationError):
        service.generate_text(PROMPT, {})


@pytest.mark.parametrize("last", [RateLimitedError("busy"), DAILY])
def test_the_limit_that_ends_first_is_reported(last: Exception) -> None:
    with pytest.raises(RateLimitedError) as raised:
        FallbackAIService([_Service(DAILY), _Service(last)]).generate_text(PROMPT, {})
    assert raised.value is last
