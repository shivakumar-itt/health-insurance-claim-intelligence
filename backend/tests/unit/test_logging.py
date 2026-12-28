from __future__ import annotations

import ast
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

from app.core.logging import (
    CONTEXT_KEY,
    JsonFormatter,
    RequestIdFilter,
    configure_logging,
    set_request_id,
)
from app.core.settings import PROJECT_ROOT, LogLevel
from tests.conftest import load_test_settings

APP_DIR: Final = PROJECT_ROOT / "backend" / "app"
LOG_METHODS: Final = frozenset(
    {"debug", "info", "warning", "error", "exception", "critical", "log"}
)


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    """These tests reconfigure global logging; put the configured level back afterwards."""
    yield
    configure_logging(load_test_settings().log_level)


def _record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("test.logger", logging.INFO, __file__, 1, message, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_emits_one_json_object_with_context() -> None:
    record = _record("Case analysed", **{CONTEXT_KEY: {"case_id": "c-1", "findings": 3}})
    RequestIdFilter().filter(record)
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "Case analysed"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "test.logger"
    assert payload[CONTEXT_KEY] == {"case_id": "c-1", "findings": 3}
    assert "timestamp" in payload


def test_request_id_is_attached_to_records() -> None:
    set_request_id("req-123")
    record = _record("hello")
    RequestIdFilter().filter(record)
    assert json.loads(JsonFormatter().format(record))["request_id"] == "req-123"


def test_configure_logging_is_idempotent() -> None:
    configure_logging(LogLevel.WARNING)
    configure_logging(LogLevel.WARNING)
    root = logging.getLogger()
    assert root.level == logging.WARNING
    assert len(root.handlers) == 1


def test_uvicorn_access_log_is_muted() -> None:
    configure_logging(LogLevel.INFO)
    access = logging.getLogger("uvicorn.access")
    assert access.propagate is False
    assert access.handlers == []


def test_sql_echo_is_suppressed() -> None:
    configure_logging(LogLevel.DEBUG)
    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING


def _bare_extra_calls(path: Path) -> list[str]:
    """Logging calls whose ``extra`` is not ``{CONTEXT_KEY: {...}}`` (the formatter drops it)."""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in LOG_METHODS:
            continue
        for keyword in node.keywords:
            if keyword.arg != "extra":
                continue
            value = keyword.value
            wrapped = (
                isinstance(value, ast.Dict)
                and len(value.keys) == 1
                and isinstance(value.keys[0], ast.Name)
                and value.keys[0].id == "CONTEXT_KEY"
            )
            if not wrapped:
                found.append(f"{path.relative_to(APP_DIR)}:{node.lineno}")
    return found


def test_every_log_call_passes_its_fields_under_the_context_key() -> None:
    offenders = [hit for path in sorted(APP_DIR.rglob("*.py")) for hit in _bare_extra_calls(path)]
    assert offenders == []
