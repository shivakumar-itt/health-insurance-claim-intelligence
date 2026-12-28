"""The one place where exceptions become HTTP responses.

Every error response has the same ``ErrorResponse`` body. Request bodies, uploaded
file contents and rejected input values are never echoed or logged.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from http import HTTPStatus
from types import MappingProxyType
from typing import Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.schemas.errors import ErrorDetail, ErrorResponse
from app.core.errors import AppError, ErrorCode
from app.core.logging import CONTEXT_KEY, get_request_id

logger = logging.getLogger(__name__)

STATUS_BY_ERROR_CODE: Final[Mapping[ErrorCode, HTTPStatus]] = MappingProxyType(
    {
        ErrorCode.NOT_FOUND: HTTPStatus.NOT_FOUND,
        ErrorCode.INVALID_INPUT: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.UNSUPPORTED_FILE_TYPE: HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
        ErrorCode.FILE_TOO_LARGE: HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        ErrorCode.UNREADABLE_DOCUMENT: HTTPStatus.UNPROCESSABLE_ENTITY,
        ErrorCode.CONFLICT: HTTPStatus.CONFLICT,
        ErrorCode.RULE_NOT_VERIFIED: HTTPStatus.CONFLICT,
        ErrorCode.EXTERNAL_SERVICE_UNAVAILABLE: HTTPStatus.SERVICE_UNAVAILABLE,
        ErrorCode.RATE_LIMITED: HTTPStatus.TOO_MANY_REQUESTS,
        ErrorCode.AI_DAILY_LIMIT_REACHED: HTTPStatus.TOO_MANY_REQUESTS,
        # The server's provider account lacks credit, not the caller: 503, never 402.
        ErrorCode.AI_CREDITS_EXHAUSTED: HTTPStatus.SERVICE_UNAVAILABLE,
        ErrorCode.INVALID_MODEL_OUTPUT: HTTPStatus.BAD_GATEWAY,
        ErrorCode.CONFIGURATION_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
        ErrorCode.INTERNAL_ERROR: HTTPStatus.INTERNAL_SERVER_ERROR,
    }
)

# Framework-raised HTTP errors (unknown route, wrong method, ...) mapped to our codes.
ERROR_CODE_BY_HTTP_STATUS: Final[Mapping[int, ErrorCode]] = MappingProxyType(
    {
        HTTPStatus.NOT_FOUND: ErrorCode.NOT_FOUND,
        HTTPStatus.TOO_MANY_REQUESTS: ErrorCode.RATE_LIMITED,
        HTTPStatus.SERVICE_UNAVAILABLE: ErrorCode.EXTERNAL_SERVICE_UNAVAILABLE,
    }
)

INVALID_REQUEST_MESSAGE: Final = "The request is invalid. Check the highlighted fields."
INTERNAL_ERROR_MESSAGE: Final = "Something went wrong on our side. Please try again."


def _response(
    status: HTTPStatus | int,
    code: ErrorCode,
    message: str,
    details: list[ErrorDetail] | None = None,
    retry_at: datetime | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        code=code,
        message=message,
        request_id=get_request_id(),
        details=details,
        retry_at=retry_at,
    )
    return JSONResponse(
        status_code=int(status),
        content=body.model_dump(mode="json", by_alias=True, exclude_none=True),
    )


def build_internal_error_response() -> JSONResponse:
    """Last-resort 500 response; used by the request-context middleware boundary."""
    return _response(
        HTTPStatus.INTERNAL_SERVER_ERROR, ErrorCode.INTERNAL_ERROR, INTERNAL_ERROR_MESSAGE
    )


async def _handle_app_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover - registration guarantees the type
        raise exc
    status = STATUS_BY_ERROR_CODE[exc.code]
    log = logger.error if status >= HTTPStatus.INTERNAL_SERVER_ERROR else logger.warning
    log(
        "Request failed with application error",
        extra={CONTEXT_KEY: {"code": exc.code.value, "path": request.url.path}},
    )
    return _response(status, exc.code, exc.message, retry_at=exc.retry_at)


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    # Only location and message: pydantic's "input" field may hold personal data.
    details = [
        ErrorDetail(location=list(error.get("loc", ())), message=str(error.get("msg", "")))
        for error in exc.errors()
    ]
    logger.info(
        "Request validation failed",
        extra={CONTEXT_KEY: {"path": request.url.path, "error_count": len(details)}},
    )
    return _response(
        HTTPStatus.UNPROCESSABLE_ENTITY, ErrorCode.INVALID_INPUT, INVALID_REQUEST_MESSAGE, details
    )


async def _handle_http_error(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover
        raise exc
    code = ERROR_CODE_BY_HTTP_STATUS.get(exc.status_code, ErrorCode.INVALID_INPUT)
    if exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR:
        code = ErrorCode.INTERNAL_ERROR
    return _response(exc.status_code, code, str(exc.detail))


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_error)
