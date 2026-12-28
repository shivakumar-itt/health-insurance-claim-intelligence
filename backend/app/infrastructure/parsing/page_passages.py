"""``DocumentParser`` for plan documents: the printed text of each page, cut into passages.

Insurers' brochures are full of pictures, and Docling's layout and OCR need about ten minutes for
one of them. The page text takes seconds and keeps the words as printed, which answers must quote.
A passage never crosses pages and has no section name.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator

from app.core.errors import UnreadableDocumentError
from app.domain.ports import PageTextReader, ParsedChunk, ParsedDocument
from app.infrastructure.parsing.tokenizer import load_tokenizer

TokenCounter = Callable[[str], int]


class PagePassageParser:
    def __init__(self, reader: PageTextReader, tokenizer_model: str, max_tokens: int) -> None:
        self._reader = reader
        self._model = tokenizer_model
        self._max_tokens = max_tokens
        self._count: TokenCounter | None = None
        self._lock = threading.Lock()

    def parse(self, data: bytes, file_name: str) -> ParsedDocument:
        """Read a PDF. ``file_name`` is accepted for the port but not used."""
        del file_name
        pages = self._reader.pages(data)
        count = self._counter()
        chunks = tuple(
            ParsedChunk(text=passage, page=number, section=None)
            for number, text in enumerate(pages, start=1)
            for passage in split_passages(text, self._max_tokens, count)
        )
        if not chunks:
            msg = "No readable text was found in the document"
            raise UnreadableDocumentError(msg)
        return ParsedDocument(page_count=len(pages), chunks=chunks)

    def _counter(self) -> TokenCounter:
        with self._lock:
            if self._count is None:
                self._count = load_tokenizer(self._model, self._max_tokens).count_tokens
            return self._count


def split_passages(text: str, max_tokens: int, count: TokenCounter) -> Iterator[str]:
    """Whole lines, as many as fit; only a line that is too long on its own is cut, at a space."""
    passage: list[str] = []
    for line in _fitting_lines(text, max_tokens, count):
        if passage and count("\n".join([*passage, line])) > max_tokens:
            yield "\n".join(passage)
            passage = []
        passage.append(line)
    if passage:
        yield "\n".join(passage)


def _fitting_lines(text: str, max_tokens: int, count: TokenCounter) -> Iterator[str]:
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if count(line) <= max_tokens:
            yield line
            continue
        part = ""
        for word in line.split():
            longer = f"{part} {word}".strip()
            if part and count(longer) > max_tokens:
                yield part
                longer = word
            part = longer
        yield part
