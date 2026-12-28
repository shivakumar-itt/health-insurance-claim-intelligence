"""Uploaded files: validation (PDF only, size and count limits) and storage keys."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import PurePath
from typing import Final

from app.core.errors import FileTooLargeError, InvalidInputError, UnsupportedFileTypeError
from app.domain.enums import DocumentType

PDF_CONTENT_TYPE: Final = "application/pdf"
PDF_SIGNATURE: Final = b"%PDF-"
MAX_FILE_NAME_LENGTH: Final = 255  # documents.file_name column length
DEFAULT_FILE_NAME: Final = "document.pdf"
POLICY_FOLDER: Final = "policies"
CASE_FOLDER: Final = "cases"
POLICY_FILE_NAME: Final = "policy.pdf"
PDF_SUFFIX: Final = ".pdf"


@dataclass(frozen=True, slots=True)
class UploadLimits:
    max_file_bytes: int
    max_files: int


@dataclass(frozen=True, slots=True)
class UploadedFile:
    file_name: str
    content_type: str | None
    data: bytes


@dataclass(frozen=True, slots=True)
class ClaimUpload:
    file: UploadedFile
    document_type: DocumentType

    def __post_init__(self) -> None:
        if self.document_type is DocumentType.POLICY:
            msg = "Upload the policy as the policy file, not as a claim document"
            raise InvalidInputError(msg)


def check_upload_count(count: int, limits: UploadLimits) -> None:
    if count > limits.max_files:
        msg = f"At most {limits.max_files} files can be uploaded at once"
        raise InvalidInputError(msg)


def check_pdf(upload: UploadedFile, limits: UploadLimits) -> None:
    """PDF by declared type and by content; within the size limit; not empty."""
    if upload.content_type != PDF_CONTENT_TYPE or not upload.data.startswith(PDF_SIGNATURE):
        msg = "Only PDF files can be uploaded"
        raise UnsupportedFileTypeError(msg)
    if len(upload.data) > limits.max_file_bytes:
        msg = f"Each file must be at most {limits.max_file_bytes} bytes"
        raise FileTooLargeError(msg)


def safe_file_name(raw: str) -> str:
    """The base name only (no folders), shortened to fit the database column."""
    name = PurePath(raw.replace("\\", "/")).name.strip()
    return (name or DEFAULT_FILE_NAME)[-MAX_FILE_NAME_LENGTH:]


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def policy_folder(policy_id: str) -> str:
    return f"{POLICY_FOLDER}/{policy_id}"


def policy_storage_key(policy_id: str) -> str:
    """Policies are stored once per content hash and shared by every case that uses them."""
    return f"{policy_folder(policy_id)}/{POLICY_FILE_NAME}"


def case_folder(case_id: uuid.UUID) -> str:
    return f"{CASE_FOLDER}/{case_id}"


def document_storage_key(case_id: uuid.UUID, document_id: uuid.UUID) -> str:
    return f"{case_folder(case_id)}/{document_id}{PDF_SUFFIX}"
