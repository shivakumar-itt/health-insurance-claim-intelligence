"""``DocumentParser`` with Docling: layout, tables and OCR, then structure-aware chunks.

- Conversion runs locally; Docling's remote services stay disabled (privacy).
- Chunks come from Docling's ``HybridChunker``: split by section and clause, tables kept together
  where possible, sized in tokens of the dense embedding model's own tokenizer (spec 13.4).
- Each chunk keeps its first page and its heading path (the section). Its text is the
  heading-contextualised text, which is also what gets embedded. A chunk without page
  provenance is skipped, never given an invented page.

Docling (with PyTorch) takes ~15-20 s to import and its models ~10 s to load, so neither happens
when the module is imported: ``preload`` does it ahead of time, else the first parse does. The
converter and tokenizer are then reused; parsing is serialised with a lock because Docling's
converter is not documented as thread-safe.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from io import BytesIO
from typing import TYPE_CHECKING, Final

from app.core.errors import UnreadableDocumentError
from app.core.logging import CONTEXT_KEY
from app.domain.ports import ParsedChunk, ParsedDocument
from app.infrastructure.parsing.tokenizer import load_tokenizer

if TYPE_CHECKING:
    from docling.document_converter import DocumentConverter
    from docling_core.transforms.chunker.base import BaseChunk
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.types.doc.document import DoclingDocument

logger = logging.getLogger(__name__)

SECTION_SEPARATOR: Final = " > "
# Docling reads the stream name to pick a backend; the real file name is never needed (or logged).
STREAM_NAME: Final = "document.pdf"
UNREADABLE_MESSAGE: Final = "The document could not be read; upload a valid, unlocked PDF"


@dataclass(frozen=True, slots=True)
class DoclingOptions:
    ocr_enabled: bool
    table_structure_enabled: bool
    tokenizer_model: str
    chunk_max_tokens: int


@dataclass(frozen=True, slots=True)
class _Engine:
    converter: DocumentConverter
    chunker: HybridChunker


class DoclingParser:
    def __init__(self, options: DoclingOptions) -> None:
        self._options = options
        self._engine: _Engine | None = None
        self._lock = threading.Lock()

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        """Parse a PDF. ``file_name`` is accepted for the port but never logged (personal data)."""
        del file_name
        started = time.monotonic()
        with self._lock:
            engine = self._engine or self._load()
            document = _convert(engine.converter, data)
            chunks = _chunks(engine.chunker, document)
        if not chunks:
            msg = "No readable text was found in the document"
            raise UnreadableDocumentError(msg)
        pages = len(document.pages)
        logger.info(
            "Document parsed",
            extra={
                CONTEXT_KEY: {
                    "pages": pages,
                    "chunks": len(chunks),
                    "duration_ms": round((time.monotonic() - started) * 1000),
                }
            },
        )
        return ParsedDocument(page_count=pages, chunks=chunks)

    def preload(self) -> None:
        """Load everything the first parse needs. A parse that arrives meanwhile waits for it."""
        from docling.datamodel.base_models import InputFormat  # noqa: PLC0415 - slow import

        started = time.monotonic()
        with self._lock:
            engine = self._engine or self._load()
            engine.converter.initialize_pipeline(InputFormat.PDF)
        logger.info(
            "Document parser ready",
            extra={CONTEXT_KEY: {"duration_ms": round((time.monotonic() - started) * 1000)}},
        )

    def _load(self) -> _Engine:
        from docling.datamodel.base_models import InputFormat  # noqa: PLC0415 - slow import
        from docling.datamodel.pipeline_options import PdfPipelineOptions  # noqa: PLC0415
        from docling.document_converter import DocumentConverter, PdfFormatOption  # noqa: PLC0415
        from docling_core.transforms.chunker.hybrid_chunker import HybridChunker  # noqa: PLC0415

        logger.info("Loading document parser models")
        options = self._options
        tokenizer = load_tokenizer(options.tokenizer_model, options.chunk_max_tokens)
        pipeline = PdfPipelineOptions(
            do_ocr=options.ocr_enabled,
            do_table_structure=options.table_structure_enabled,
            enable_remote_services=False,
        )
        self._engine = _Engine(
            converter=DocumentConverter(
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline)}
            ),
            chunker=HybridChunker(tokenizer=tokenizer),
        )
        return self._engine


def _convert(converter: DocumentConverter, data: bytes) -> DoclingDocument:
    from docling.datamodel.base_models import ConversionStatus  # noqa: PLC0415 - slow import
    from docling.exceptions import ConversionError, DocumentLoadError  # noqa: PLC0415
    from docling_core.types.io import DocumentStream  # noqa: PLC0415

    stream = DocumentStream(name=STREAM_NAME, stream=BytesIO(data))
    try:
        result = converter.convert(stream, raises_on_error=True)
    except (ConversionError, DocumentLoadError) as exc:
        raise UnreadableDocumentError(UNREADABLE_MESSAGE) from exc
    if result.status is ConversionStatus.PARTIAL_SUCCESS:
        logger.warning("Document parsed with some pages unreadable")
    elif result.status is not ConversionStatus.SUCCESS:
        raise UnreadableDocumentError(UNREADABLE_MESSAGE)
    return result.document


def _chunks(chunker: HybridChunker, document: DoclingDocument) -> tuple[ParsedChunk, ...]:
    parsed: list[ParsedChunk] = []
    without_page = 0
    for chunk in chunker.chunk(dl_doc=document):
        text = chunker.contextualize(chunk=chunk).strip()
        if not text:
            continue
        page = _first_page(chunk)
        if page is None:  # never invent a page: a finding could cite it
            without_page += 1
            continue
        parsed.append(ParsedChunk(text=text, page=page, section=_section(chunk)))
    if without_page:
        logger.warning(
            "Chunks without page provenance skipped", extra={CONTEXT_KEY: {"count": without_page}}
        )
    return tuple(parsed)


def _first_page(chunk: BaseChunk) -> int | None:
    from docling_core.transforms.chunker.doc_chunk import DocChunk  # noqa: PLC0415

    if not isinstance(chunk, DocChunk):
        return None
    return min((prov.page_no for item in chunk.meta.doc_items for prov in item.prov), default=None)


def _section(chunk: BaseChunk) -> str | None:
    from docling_core.transforms.chunker.doc_chunk import DocChunk  # noqa: PLC0415

    headings = chunk.meta.headings if isinstance(chunk, DocChunk) else None
    return SECTION_SEPARATOR.join(headings) if headings else None
