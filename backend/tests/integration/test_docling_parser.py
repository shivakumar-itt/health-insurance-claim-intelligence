"""Docling parsing and chunking of synthetic PDFs (models download on first run; CPU only)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING, cast

import pytest
from docling_core.transforms.chunker.doc_chunk import DocChunk, DocMeta
from docling_core.types.doc.base import BoundingBox
from docling_core.types.doc.common.reference import ProvenanceItem
from docling_core.types.doc.items.text import TextItem
from docling_core.types.doc.labels import DocItemLabel

from app.core.errors import UnreadableDocumentError
from app.core.settings import Settings
from app.domain.ports import ParsedChunk, ParsedDocument
from app.infrastructure.embeddings.bge_embedder import BgeEmbedder
from app.infrastructure.parsing.docling_parser import DoclingOptions, DoclingParser, _chunks
from app.infrastructure.parsing.pdf_page_text import PdfPageText
from tests.fixtures.synthetic_pdfs import (
    EXCLUSIONS_PAGE,
    POLICY_A,
    POLICY_PAGE_COUNT,
    WAITING_PERIOD_PAGE,
    long_section_pdf,
    policy_pdf,
    scanned_page_pdf,
)

if TYPE_CHECKING:
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.types.doc.document import DoclingDocument

pytestmark = pytest.mark.integration

FILE_NAME = "synthetic-policy.pdf"
BGE_MAX_INPUT_TOKENS = 512  # published limit of bge-small-en-v1.5, special tokens included


def make_parser(settings: Settings) -> DoclingParser:
    return DoclingParser(
        DoclingOptions(
            ocr_enabled=settings.docling_ocr_enabled,
            table_structure_enabled=settings.docling_table_structure_enabled,
            tokenizer_model=settings.dense_embedding_model,
            chunk_max_tokens=settings.chunk_max_tokens,
        )
    )


@pytest.fixture(scope="module")
def parser(live_settings: Settings) -> DoclingParser:
    return make_parser(live_settings)


@pytest.fixture(scope="module")
def parsed(parser: DoclingParser) -> ParsedDocument:
    return parser.parse(policy_pdf(POLICY_A), FILE_NAME)


def _chunks_containing(document: ParsedDocument, text: str) -> list[int]:
    return [chunk.page for chunk in document.chunks if text.lower() in chunk.text.lower()]


def test_page_count_and_every_chunk_has_a_real_page(parsed: ParsedDocument) -> None:
    assert parsed.page_count == POLICY_PAGE_COUNT
    assert parsed.chunks
    assert all(1 <= chunk.page <= POLICY_PAGE_COUNT for chunk in parsed.chunks)


def test_clauses_keep_their_page_and_section(parsed: ParsedDocument) -> None:
    waiting = [c for c in parsed.chunks if "continuous cover from the first policy" in c.text]
    assert [c.page for c in waiting] == [WAITING_PERIOD_PAGE]
    assert waiting[0].section is not None
    assert "waiting period" in waiting[0].section.lower()
    assert EXCLUSIONS_PAGE in _chunks_containing(parsed, POLICY_A.unique_exclusion)


def test_table_rows_stay_together(parsed: ParsedDocument) -> None:
    row = [
        c
        for c in parsed.chunks
        if POLICY_A.specific_illness in c.text and str(POLICY_A.specific_illness_months) in c.text
    ]
    assert row, "the waiting-period table row was split from its value"
    assert all(c.page == WAITING_PERIOD_PAGE for c in row)


def test_long_sections_are_split_to_fit_the_embedding_model(
    parser: DoclingParser, live_settings: Settings
) -> None:
    document = parser.parse(long_section_pdf(), FILE_NAME)
    dense = BgeEmbedder(
        live_settings.dense_embedding_model,
        live_settings.embedding_cache_dir,
        live_settings.embedding_batch_size,
    )
    counts = dense.token_counts([chunk.text for chunk in document.chunks])
    assert len(document.chunks) > 1, "the long section was not split"
    assert max(counts) <= BGE_MAX_INPUT_TOKENS
    assert all(chunk.section == "5. General Conditions" for chunk in document.chunks)


def test_scanned_page_is_read_with_ocr(parser: DoclingParser) -> None:
    document = parser.parse(scanned_page_pdf(), FILE_NAME)
    text = " ".join(chunk.text for chunk in document.chunks).lower()
    assert "room rent" in text
    assert "per day" in text
    assert document.page_count == 1


@pytest.mark.parametrize("data", [b"", b"not a pdf at all", b"%PDF-1.7\n%%EOF"])
def test_unreadable_input_is_rejected(parser: DoclingParser, data: bytes) -> None:
    with pytest.raises(UnreadableDocumentError):
        parser.parse(data, FILE_NAME)


class _FakeChunker:
    """Stands in for HybridChunker so edge cases in chunk assembly can be fed directly."""

    def __init__(self, chunks: list[DocChunk]) -> None:
        self._chunks = chunks

    def chunk(self, dl_doc: object) -> Iterator[DocChunk]:
        del dl_doc
        return iter(self._chunks)

    def contextualize(self, chunk: DocChunk) -> str:
        return chunk.text


def _doc_chunk(text: str, pages: list[int], headings: list[str] | None) -> DocChunk:
    box = BoundingBox(l=0, t=10, r=10, b=0)
    item = TextItem(
        self_ref="#/texts/0",
        label=DocItemLabel.TEXT,
        orig=text,
        text=text,
        prov=[ProvenanceItem(page_no=page, bbox=box, charspan=(0, len(text))) for page in pages],
    )
    return DocChunk(text=text, meta=DocMeta(doc_items=[item], headings=headings))


def test_chunks_without_a_page_or_text_are_skipped_never_given_a_page(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = _FakeChunker(
        [
            _doc_chunk("Clause on pages 3 and 2", [3, 2], ["4. Room Rent", "4.1 Limit"]),
            _doc_chunk("Clause with no provenance", [], None),
            _doc_chunk("   ", [1], None),
        ]
    )
    with caplog.at_level(logging.WARNING):
        chunks = _chunks(cast("HybridChunker", fake), cast("DoclingDocument", object()))
    assert chunks == (
        ParsedChunk(text="Clause on pages 3 and 2", page=2, section="4. Room Rent > 4.1 Limit"),
    )
    assert "without page provenance" in caplog.text


# ---------------------------------------------------------------- plain page text (plan documents)


def test_page_text_keeps_pages_and_lines() -> None:
    pages = PdfPageText().pages(policy_pdf(POLICY_A))
    assert len(pages) == POLICY_PAGE_COUNT
    assert len(pages[WAITING_PERIOD_PAGE - 1].splitlines()) > 1
    assert "continuous cover" in " ".join(pages[WAITING_PERIOD_PAGE - 1].split())


@pytest.mark.parametrize("data", [b"%PDF-1.7 broken", scanned_page_pdf()])
def test_page_text_refuses_files_without_text(data: bytes) -> None:
    with pytest.raises(UnreadableDocumentError):
        PdfPageText().pages(data)
