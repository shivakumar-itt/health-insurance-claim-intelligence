"""Request context: request ID propagation, access logging and the last-resort error boundary."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Final

from fastapi import FastAPI, Request, Response

from app.api.error_handlers import build_internal_error_response
from app.core.logging import CONTEXT_KEY, set_request_id

logger = logging.getLogger(__name__)

# Accept a caller-supplied request ID only if it is short and plain (prevents log injection).
_SAFE_REQUEST_ID: Final = re.compile(r"^[A-Za-z0-9-]{1,64}$")
_MS_PER_SECOND: Final = 1000

# Knowing one of these path values gives access to what it names, so it is not logged.
_SECRET_PATH_PARAMS: Final = ("conversation_id",)
_HIDDEN: Final = "***"

CallNext = Callable[[Request], Awaitable[Response]]


def _resolve_request_id(raw: str | None) -> str:
    if raw is not None and _SAFE_REQUEST_ID.fullmatch(raw):
        return raw
    return uuid.uuid4().hex


def _loggable_path(request: Request) -> str:
    path = request.url.path
    for name in _SECRET_PATH_PARAMS:
        if value := request.path_params.get(name):
            path = path.replace(str(value), _HIDDEN)
    return path


def install_request_context(app: FastAPI, request_id_header: str) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next: CallNext) -> Response:
        request_id = _resolve_request_id(request.headers.get(request_id_header))
        set_request_id(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # outermost boundary: log with traceback, return a safe 500
            logger.exception(
                "Unhandled error while processing request",
                extra={CONTEXT_KEY: {"method": request.method, "path": _loggable_path(request)}},
            )
            response = build_internal_error_response()
        response.headers[request_id_header] = request_id
        logger.info(
            "Request completed",
            extra={
                CONTEXT_KEY: {
                    "method": request.method,
                    "path": _loggable_path(request),
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * _MS_PER_SECOND, 1),
                }
            },
        )
        return response
