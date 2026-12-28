from __future__ import annotations

import uuid

import pytest

from app.core.errors import FileTooLargeError, InvalidInputError, UnsupportedFileTypeError
from app.domain.enums import DocumentType
from app.domain.ports import ParsedChunk
from app.services.document_text import locate_quote, marked_text, page_texts
from app.services.uploads import (
    PDF_CONTENT_TYPE,
    ClaimUpload,
    UploadedFile,
    UploadLimits,
    check_pdf,
    check_upload_count,
    document_storage_key,
    policy_storage_key,
    safe_file_name,
)

LIMITS = UploadLimits(max_file_bytes=20, max_files=2)


def test_pdf_accepted() -> None:
    check_pdf(UploadedFile("a.pdf", PDF_CONTENT_TYPE, b"%PDF-1.7 tiny"), LIMITS)


@pytest.mark.parametrize(
    "upload",
    [
        UploadedFile("a.pdf", "text/plain", b"%PDF-1.7"),
        UploadedFile("a.pdf", PDF_CONTENT_TYPE, b"MZ not a pdf"),
        UploadedFile("a.pdf", None, b"%PDF-1.7"),
    ],
)
def test_non_pdf_rejected(upload: UploadedFile) -> None:
    with pytest.raises(UnsupportedFileTypeError):
        check_pdf(upload, LIMITS)


def test_oversized_rejected() -> None:
    with pytest.raises(FileTooLargeError):
        check_pdf(UploadedFile("a.pdf", PDF_CONTENT_TYPE, b"%PDF-" + b"x" * 30), LIMITS)


def test_count_limit() -> None:
    check_upload_count(2, LIMITS)
    with pytest.raises(InvalidInputError):
        check_upload_count(3, LIMITS)


def test_policy_is_not_a_claim_document() -> None:
    with pytest.raises(InvalidInputError):
        ClaimUpload(UploadedFile("p.pdf", PDF_CONTENT_TYPE, b"%PDF-"), DocumentType.POLICY)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("bill.pdf", "bill.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\x\\letter.pdf", "letter.pdf"),
        ("", "document.pdf"),
        ("   ", "document.pdf"),
    ],
)
def test_safe_file_name(raw: str, expected: str) -> None:
    assert safe_file_name(raw) == expected


def test_storage_keys() -> None:
    case_id, doc_id = uuid.uuid4(), uuid.uuid4()
    assert document_storage_key(case_id, doc_id) == f"cases/{case_id}/{doc_id}.pdf"
    assert policy_storage_key("ab" * 32) == f"policies/{'ab' * 32}/policy.pdf"


CHUNKS = (
    ParsedChunk("First page text.", 1, "A"),
    ParsedChunk("Second page, part one.", 2, "B"),
    ParsedChunk("Second page, part two.", 2, "C"),
)


def test_page_texts_join_chunks_per_page() -> None:
    assert page_texts(CHUNKS) == {
        1: "First page text.",
        2: "Second page, part one.\nSecond page, part two.",
    }


def test_marked_text_keeps_whole_pages_within_limit() -> None:
    pages = page_texts(CHUNKS)
    full = marked_text(pages, 10_000)
    assert full.startswith("[Page 1]\nFirst page text.")
    assert "[Page 2]" in full
    assert marked_text(pages, 30) == "[Page 1]\nFirst page text."
    assert marked_text(pages, 12) == "[Page 1]\nFir"


def test_locate_quote_prefers_a_single_chunk_then_the_page() -> None:
    in_chunk = locate_quote("part two", 2, CHUNKS, 90.0)
    assert in_chunk is not None
    assert (in_chunk.page, in_chunk.section) == (2, "C")
    across = locate_quote("part one. Second page", 2, CHUNKS, 90.0)
    assert across is not None
    assert (across.page, across.section) == (2, None)
    assert locate_quote("part two", 1, CHUNKS, 90.0) is None
