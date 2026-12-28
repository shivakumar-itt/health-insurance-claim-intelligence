"""Page-marked text built from parsed chunks, as sent to the language model and checked against."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from app.domain.evidence import quote_in_text

PAGE_SEPARATOR: Final = "\n\n"


class TextChunk(Protocol):
    """A parsed chunk (claim paper) or an indexed chunk (policy): text with its page."""

    @property
    def text(self) -> str: ...

    @property
    def page(self) -> int: ...

    @property
    def section(self) -> str | None: ...


@dataclass(frozen=True, slots=True)
class Located:
    """Where a quote was found: the page, and the chunk's section if one chunk holds it."""

    page: int
    section: str | None
    text: str  # the text the quote was found in (the chunk's, or the whole page's)


def page_texts(chunks: Iterable[TextChunk]) -> dict[int, str]:
    """Text of each page (chunks joined in order), pages ascending."""
    pages: dict[int, list[str]] = {}
    for chunk in chunks:
        pages.setdefault(chunk.page, []).append(chunk.text)
    return {page: "\n".join(pages[page]) for page in sorted(pages)}


def page_label(page: int, section: str | None = None) -> str:
    return f"[Page {page}]" if not section else f"[Page {page} | {section}]"


def marked_text(pages: Mapping[int, str], max_chars: int) -> str:
    """``[Page n]`` + text for each page, whole pages only, at most ``max_chars`` characters
    (the first page is cut if it alone is longer)."""
    parts: list[str] = []
    used = 0
    for page, text in pages.items():
        part = f"{page_label(page)}\n{text}"
        cost = len(part) + (len(PAGE_SEPARATOR) if parts else 0)
        if used + cost > max_chars:
            if not parts:
                parts.append(part[:max_chars])
            break
        parts.append(part)
        used += cost
    return PAGE_SEPARATOR.join(parts)


def marked_chunks(chunks: Sequence[TextChunk]) -> str:
    return PAGE_SEPARATOR.join(f"{page_label(c.page, c.section)}\n{c.text}" for c in chunks)


def chunks_within(chunks: Iterable[TextChunk], max_chars: int) -> list[TextChunk]:
    """The first chunks, whole ones only, whose text is at most ``max_chars`` characters."""
    kept: list[TextChunk] = []
    used = 0
    for chunk in chunks:
        used += len(chunk.text)
        if used > max_chars:
            break
        kept.append(chunk)
    return kept


def locate_quote(
    quote: str, page: int | None, chunks: Sequence[TextChunk], threshold: float
) -> Located | None:
    """Find ``quote`` in a chunk (on ``page`` if given), else in the whole page's text."""
    candidates = [c for c in chunks if page is None or c.page == page]
    for chunk in candidates:
        if quote_in_text(quote, chunk.text, threshold):
            return Located(chunk.page, chunk.section, chunk.text)
    for number, text in page_texts(candidates).items():
        if quote_in_text(quote, text, threshold):
            return Located(number, None, text)
    return None
