"""Multipart helpers: read uploaded files within the size limit, pair claim papers with their
document types, and validate the ``details`` JSON field like any other request body."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

from fastapi import UploadFile
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.core.errors import FileTooLargeError, InvalidInputError
from app.domain.enums import DocumentType
from app.services.uploads import ClaimUpload, UploadedFile, UploadLimits, check_upload_count

ModelT = TypeVar("ModelT", bound=BaseModel)
DETAILS_LOCATION = ("body", "details")


def read_upload(upload: UploadFile, limits: UploadLimits) -> UploadedFile:
    """Read at most one byte past the limit, so an oversized file is never held in memory."""
    data = upload.file.read(limits.max_file_bytes + 1)
    if len(data) > limits.max_file_bytes:
        msg = f"Each file must be at most {limits.max_file_bytes} bytes"
        raise FileTooLargeError(msg)
    return UploadedFile(upload.filename or "", upload.content_type, data)


def read_claim_uploads(
    files: Sequence[UploadFile],
    document_types: Sequence[DocumentType],
    limits: UploadLimits,
    extra_files: int,
) -> tuple[ClaimUpload, ...]:
    """Each claim file with its type (same order); the count includes ``extra_files``."""
    check_upload_count(len(files) + extra_files, limits)
    if len(files) != len(document_types):
        msg = "Give one document type for each uploaded document, in the same order"
        raise InvalidInputError(msg)
    return tuple(
        ClaimUpload(read_upload(upload, limits), doc_type)
        for upload, doc_type in zip(files, document_types, strict=True)
    )


def parse_details(model: type[ModelT], raw: str) -> ModelT:
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        errors = [
            {**error, "loc": (*DETAILS_LOCATION, *error["loc"])}
            for error in exc.errors(include_input=False, include_url=False)
        ]
        raise RequestValidationError(errors) from exc
