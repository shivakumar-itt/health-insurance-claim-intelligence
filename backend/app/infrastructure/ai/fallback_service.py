"""Several models of one ``AIService``: the next one answers when one is at its limit or fails.

Free plans count requests for each model separately, so a backup can answer at once instead of
making someone wait for the first model's limit to end.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import TypeVar

from app.core.errors import AIDailyLimitError, ExternalServiceError
from app.core.logging import CONTEXT_KEY
from app.domain.enums import PromptName
from app.domain.ports import AIService

logger = logging.getLogger(__name__)

OutputT = TypeVar("OutputT")


class FallbackAIService:
    def __init__(self, services: Sequence[AIService]) -> None:
        self._services = services

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        return self._first_answer(lambda service: service.generate_json(prompt, variables))

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        return self._first_answer(lambda service: service.generate_text(prompt, variables))

    def _first_answer(self, ask: Callable[[AIService], OutputT]) -> OutputT:
        errors: list[ExternalServiceError] = []
        for service in self._services:
            try:
                return ask(service)
            except ExternalServiceError as error:
                errors.append(error)
                logger.info(
                    "Language model could not answer",
                    extra={CONTEXT_KEY: {"model_number": len(errors), "code": error.code.value}},
                )
        # A limit of a minute ends sooner than a daily one, so it is the one to report.
        raise next((e for e in errors if not isinstance(e, AIDailyLimitError)), errors[0])
