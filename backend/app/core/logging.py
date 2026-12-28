"""Structured (JSON-lines) logging configured in one place.

Rules for callers:
- Use ``logging.getLogger(__name__)``.
- Pass structured context with ``extra={"context": {...}}``.
- Never log document contents, extracted field values or personal data:
  log identifiers (case ID, document ID, policy ID), counts and timings only.
"""

from __future__ import annotations

import json
import logging
import logging.config
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Final

from app.core.settings import LogLevel

CONTEXT_KEY: Final = "context"
NO_REQUEST_ID: Final = "-"

_request_id: ContextVar[str] = ContextVar("request_id", default=NO_REQUEST_ID)

# Loggers from servers and libraries that should share our formatter.
_ROUTED_LOGGERS: Final = ("uvicorn", "uvicorn.error", "alembic", "sqlalchemy")
# Muted: the request-context middleware writes the structured access log instead
# (uvicorn's access line duplicates it and includes the client IP address).
_MUTED_LOGGERS: Final = ("uvicorn.access",)


def set_request_id(request_id: str) -> None:
    _request_id.set(request_id)


def get_request_id() -> str:
    return _request_id.get()


class RequestIdFilter(logging.Filter):
    """Attach the current request ID to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


class JsonFormatter(logging.Formatter):
    """Render each record as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", NO_REQUEST_ID),
        }
        context = getattr(record, CONTEXT_KEY, None)
        if isinstance(context, dict):
            payload[CONTEXT_KEY] = context
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: LogLevel) -> None:
    """Configure the root logger. Safe to call more than once (idempotent)."""
    handler_name = "json_stdout"
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {"request_id": {"()": RequestIdFilter}},
            "formatters": {"json": {"()": JsonFormatter}},
            "handlers": {
                handler_name: {
                    "class": "logging.StreamHandler",
                    "stream": "ext://sys.stdout",
                    "formatter": "json",
                    "filters": ["request_id"],
                }
            },
            "root": {"level": level.value, "handlers": [handler_name]},
            "loggers": {
                **{
                    name: {"handlers": [], "propagate": True, "level": level.value}
                    for name in _ROUTED_LOGGERS
                },
                **{name: {"handlers": [], "propagate": False} for name in _MUTED_LOGGERS},
            },
        }
    )
    # SQL echo would leak query parameters (personal data); keep it at WARNING.
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
