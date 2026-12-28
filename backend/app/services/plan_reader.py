"""Read plan details from an insurer's document: the model copies words, code checks them.

A detail is kept only if its quote is on a page that was sent and supports the value, and neither is
an unfilled blank of a template. Anything else counts as "not in the document".
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Final

from pydantic import BaseModel, ConfigDict

from app.core.logging import CONTEXT_KEY
from app.domain.enums import PromptName
from app.domain.evidence import new_numbers, quote_in_text, value_in_quote
from app.domain.plan_config import PlanDetail, PlanDetailGroup
from app.domain.plan_mentions import contains_phrase, words_in
from app.domain.plans import PlanFact
from app.domain.ports import AIService, ParsedChunk
from app.services.document_text import (
    PAGE_SEPARATOR,
    Located,
    locate_quote,
    marked_text,
    page_label,
)
from app.services.model_output import validated_output

logger = logging.getLogger(__name__)

FIRST_PAGE: Final = 1
PIECE_SEPARATOR: Final = ";"
EXACT: Final = 100.0  # no spelling differences allowed
_LIST_MARK = re.compile(r"^\(?\w{1,3}[.)]\s+")  # "r. ", "(iv) "
_PIECES = re.compile(r"[\n;]+")


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")

    detail: str
    value: str | None = None
    page: int | None = None
    quote: str | None = None


class _Output(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[_Item]


class PlanDetailReader:
    def __init__(
        self,
        ai: AIService,
        *,
        quote_threshold: float,
        max_chars: int,
        blank_values: Sequence[re.Pattern[str]],
    ) -> None:
        self._ai = ai
        self._threshold = quote_threshold
        self._max_chars = max_chars
        self._blanks = blank_values

    def read(
        self, plan_name: str, group: PlanDetailGroup, document: str, pages: Sequence[str]
    ) -> list[PlanFact]:
        chosen = pages_about(
            group.search_words, pages, self._max_chars, [d.page_words for d in group.details]
        )
        output = self._ai.generate_json(
            PromptName.READ_PLAN,
            {
                "plan_name": plan_name,
                "details": "\n".join(f"{d.code}, {d.most}, {d.describe}" for d in group.details),
                "document_text": marked_text(chosen, self._max_chars),
            },
        )
        chunks = [ParsedChunk(text, page, None) for page, text in chosen.items()]
        most = {detail.code: detail.most for detail in group.details}
        details = {detail.code: detail for detail in group.details}
        kept: list[PlanFact] = []
        rejected = 0
        for item in validated_output(_Output, output, "list of plan details").items:
            fact = self._checked(item, document, chunks) if item.detail in most else None
            if fact is None or _says_nothing(fact, details[fact.code]):
                rejected += 1
            elif fact.value.lower() not in {f.value.lower() for f in kept if f.code == fact.code}:
                kept.append(_with_our_words(fact, details[fact.code]))
        logger.info(
            "Plan details read",
            extra={CONTEXT_KEY: {"group": group.code, "kept": len(kept), "rejected": rejected}},
        )
        counted: Counter[str] = Counter()
        facts: list[PlanFact] = []
        for fact in kept:
            counted[fact.code] += 1
            if counted[fact.code] <= most[fact.code]:
                facts.append(fact)
        return facts

    def _checked(
        self, item: _Item, document: str, chunks: Sequence[ParsedChunk]
    ) -> PlanFact | None:
        value, quote = (" ".join((text or "").split()) for text in (item.value, item.quote))
        if not value or not quote or any(b.search(value) or b.search(quote) for b in self._blanks):
            return None
        # The model may miscount pages; what matters is the page on which the quote really is.
        located = (
            locate_quote(quote, item.page, chunks, self._threshold)
            or locate_quote(quote, None, chunks, self._threshold)
            or _locate_pieces(item.quote or "", chunks)
        )
        shown = self._insurers_words(value, quote)
        if located is None or shown is None:
            return None
        return PlanFact(item.detail, shown, quote, document, located.page)

    def _insurers_words(self, value: str, quote: str) -> str | None:
        """The value if all of it is in the quote, also as pieces ("18 years; Lifelong"). A value
        the model put together itself is replaced by the quote, unless its numbers differ."""
        pieces = [piece.strip() for piece in value.split(PIECE_SEPARATOR) if piece.strip()]
        if pieces and all(value_in_quote(piece, quote, self._threshold) for piece in pieces):
            return value
        return None if new_numbers(value, (quote,)) else quote


def _locate_pieces(quote: str, chunks: Sequence[ParsedChunk]) -> Located | None:
    """A quote made of separate lines of one page: each must be there word for word."""
    pieces = [" ".join(piece.split()) for piece in _PIECES.split(quote) if piece.strip()]
    for chunk in chunks:
        if len(pieces) > 1 and all(quote_in_text(p, chunk.text, EXACT) for p in pieces):
            return Located(chunk.page, chunk.section, chunk.text)
    return None


def _says_nothing(fact: PlanFact, detail: PlanDetail) -> bool:
    """Whether the sentence is about something else, or the value is just the detail's own name:
    "Maternity" alone may stand in the list of what is covered or of what is not."""
    if contains_phrase(fact.quote, detail.refuse_if_quoted):
        return True
    return words_in(_LIST_MARK.sub("", fact.value)) == words_in(detail.label)


def _with_our_words(fact: PlanFact, detail: PlanDetail) -> PlanFact:
    """A bare heading of a list of exclusions does not say that the item is not covered."""
    words = detail.say_first_if_quoted
    found = contains_phrase(fact.quote, words)
    if found is None or contains_phrase(fact.quote, detail.say_first_unless_quoted):
        return fact
    return replace(fact, value=f"{words[found]}{fact.value}")


def pages_about(
    words: Sequence[str],
    pages: Sequence[str],
    max_chars: int,
    needed: Iterable[Sequence[str]] = (),
) -> Mapping[int, str]:
    """The first page and the pages that mention ``words`` most, in page order, within the limit.
    For each list in ``needed``, the page that mentions it most goes before the others."""
    texts = {number: text.strip() for number, text in enumerate(pages, start=FIRST_PAGE)}
    scores = _mentions(words, texts)
    first = {FIRST_PAGE}
    for page_words in needed:
        hits = _mentions(page_words, texts)
        best = max(hits, key=lambda number: hits[number], default=FIRST_PAGE)
        if hits.get(best):
            first.add(best)
            scores[best] = max(scores[best], 1)
    ranked = sorted(
        texts,
        key=lambda number: (number != FIRST_PAGE, number not in first, -scores[number], number),
    )
    chosen: list[int] = []
    used = 0
    for number in ranked:
        cost = len(page_label(number)) + len(texts[number]) + len(PAGE_SEPARATOR) + 1
        if number != FIRST_PAGE and (scores[number] == 0 or used + cost > max_chars):
            continue
        chosen.append(number)
        used += cost
    return {number: texts[number] for number in sorted(chosen)}


def _mentions(words: Sequence[str], texts: Mapping[int, str]) -> dict[int, int]:
    return {
        number: sum(text.lower().count(word) for word in words) for number, text in texts.items()
    }
