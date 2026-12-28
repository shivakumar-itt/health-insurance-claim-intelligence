"""Application exception hierarchy.

Pure Python: usable from every layer, including the domain. Each error carries a
stable machine-readable ``ErrorCode`` and a user-safe message. Messages must never
contain document contents or personal data. The mapping to HTTP status codes lives
in ``app/api/error_handlers.py`` only.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import ClassVar


class ErrorCode(StrEnum):
    NOT_FOUND = "NOT_FOUND"
    INVALID_INPUT = "INVALID_INPUT"
    UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    UNREADABLE_DOCUMENT = "UNREADABLE_DOCUMENT"
    CONFLICT = "CONFLICT"
    RULE_NOT_VERIFIED = "RULE_NOT_VERIFIED"
    EXTERNAL_SERVICE_UNAVAILABLE = "EXTERNAL_SERVICE_UNAVAILABLE"
    RATE_LIMITED = "RATE_LIMITED"
    AI_DAILY_LIMIT_REACHED = "AI_DAILY_LIMIT_REACHED"
    AI_CREDITS_EXHAUSTED = "AI_CREDITS_EXHAUSTED"
    INVALID_MODEL_OUTPUT = "INVALID_MODEL_OUTPUT"
    CONFIGURATION_ERROR = "CONFIGURATION_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class AppError(Exception):
    """Base class for every expected, handled application error."""

    code: ClassVar[ErrorCode] = ErrorCode.INTERNAL_ERROR

    def __init__(self, message: str, retry_at: datetime | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_at = retry_at  # when trying again can work, if that is known


class NotFoundError(AppError):
    code = ErrorCode.NOT_FOUND


class InvalidInputError(AppError):
    code = ErrorCode.INVALID_INPUT


class UnsupportedFileTypeError(InvalidInputError):
    code = ErrorCode.UNSUPPORTED_FILE_TYPE


class FileTooLargeError(InvalidInputError):
    code = ErrorCode.FILE_TOO_LARGE


class UnreadableDocumentError(InvalidInputError):
    code = ErrorCode.UNREADABLE_DOCUMENT


class ConflictError(AppError):
    code = ErrorCode.CONFLICT


class RuleNotVerifiedError(AppError):
    """A rule was requested for a confident result but is marked ``verified: false``."""

    code = ErrorCode.RULE_NOT_VERIFIED


class ExternalServiceError(AppError):
    """A dependency (database, vector store, language model) failed or is unreachable."""

    code = ErrorCode.EXTERNAL_SERVICE_UNAVAILABLE


class RateLimitedError(ExternalServiceError):
    code = ErrorCode.RATE_LIMITED


class AIDailyLimitError(RateLimitedError):
    """The language-model provider accepts no more requests until the time in ``retry_at``."""

    code = ErrorCode.AI_DAILY_LIMIT_REACHED


class AICreditsExhaustedError(ExternalServiceError):
    """The language-model provider refused the request because the account has no credit left."""

    code = ErrorCode.AI_CREDITS_EXHAUSTED


class InvalidModelOutputError(ExternalServiceError):
    """The language model answered, but not in the required form (e.g. invalid or cut-off JSON)."""

    code = ErrorCode.INVALID_MODEL_OUTPUT


class ConfigurationError(AppError):
    code = ErrorCode.CONFIGURATION_ERROR


class DomainInvariantError(AppError):
    """Code tried to build a domain object that breaks a business invariant (a bug, not bad input),
    e.g. a confident finding without a source, or one that relies on an unverified rule."""

    code = ErrorCode.INTERNAL_ERROR
