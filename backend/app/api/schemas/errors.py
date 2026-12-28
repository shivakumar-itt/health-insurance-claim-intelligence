from __future__ import annotations

from datetime import datetime

from app.api.schemas.base import ApiModel
from app.core.errors import ErrorCode


class ErrorDetail(ApiModel):
    location: list[str | int]
    message: str


class ErrorResponse(ApiModel):
    code: ErrorCode
    message: str
    request_id: str
    details: list[ErrorDetail] | None = None
    retry_at: datetime | None = None
