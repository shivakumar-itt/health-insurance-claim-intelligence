"""Yes/no questions about policy clauses, answered by the model and checked by code.

A "yes" counts only with a quote that code finds in one of the clauses; the clause holding the
quote becomes the source. For questions about whether the treatment is named (specific-illness
list, exclusions), a second, code-only signal is used: is the treatment named in the clauses?
Both yes -> True; both no -> False; they disagree -> None (an open point, never a guess).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ConfigDict

from app.domain.enums import PromptName
from app.domain.evidence import quote_in_text
from app.domain.ports import AIService, PolicyChunk
from app.domain.value_objects import SourceRef
from app.services.document_text import TextChunk, marked_chunks, page_label
from app.services.model_output import validated_output

PAGES_SEPARATOR = ", "
CLAIM_PAPERS = "Claim papers"

ChunkT = TypeVar("ChunkT", bound=TextChunk)


@dataclass(frozen=True, slots=True)
class ClauseAnswer:
    supported: bool
    chunk: PolicyChunk | None = None  # the clause holding the supporting quote

    @property
    def source(self) -> SourceRef | None:
        return None if self.chunk is None else chunk_source(self.chunk)


@dataclass(frozen=True, slots=True)
class NamedAnswer:
    """Two-signal answer: ``applies`` is True/False only when model and code agree."""

    applies: bool | None
    chunk: PolicyChunk | None


class _Verdict(BaseModel):
    model_config = ConfigDict(extra="ignore")

    supported: bool
    evidence_quote: str | None = None


def chunk_source(chunk: PolicyChunk) -> SourceRef:
    return SourceRef.policy_page(chunk.page, chunk.section)


class ClauseChecker:
    def __init__(self, ai: AIService, quote_threshold: float) -> None:
        self._ai = ai
        self._threshold = quote_threshold

    def ask(self, statement: str, chunks: Sequence[PolicyChunk]) -> ClauseAnswer:
        pages = sorted({chunk.page for chunk in chunks})
        source = "Policy, " + PAGES_SEPARATOR.join(page_label(page) for page in pages)
        holder = self._holder(statement, chunks, source)
        return ClauseAnswer(supported=holder is not None, chunk=holder)

    def paper_stating(self, statement: str, chunks: Sequence[ChunkT]) -> ChunkT | None:
        """The part of the claim papers that states it, by the same test as for a clause."""
        return self._holder(statement, chunks, CLAIM_PAPERS)

    def _holder(self, statement: str, chunks: Sequence[ChunkT], source: str) -> ChunkT | None:
        """The chunk with the quote that supports the statement, if there is one. A "yes" whose
        quote is in no chunk is not evidence."""
        if not chunks:
            return None
        output = self._ai.generate_json(
            PromptName.VERIFY_FINDING,
            {
                "statement": statement,
                "evidence_source": source,
                "evidence_text": marked_chunks(chunks),
            },
        )
        verdict = validated_output(_Verdict, output, "clause check")
        quote = (verdict.evidence_quote or "").strip()
        if not verdict.supported or not quote:
            return None
        return next((c for c in chunks if quote_in_text(quote, c.text, self._threshold)), None)

    def ask_named(self, statement: str, name: str, chunks: Sequence[PolicyChunk]) -> NamedAnswer:
        answer = self.ask(statement, chunks)
        naming = self.chunk_naming(name, chunks)
        if answer.supported and naming is not None:
            return NamedAnswer(True, answer.chunk)
        if not answer.supported and naming is None:
            return NamedAnswer(False, None)
        return NamedAnswer(None, answer.chunk or naming)

    def chunk_naming(self, name: str, chunks: Sequence[PolicyChunk]) -> PolicyChunk | None:
        if not name.strip():
            return None
        return next((c for c in chunks if quote_in_text(name, c.text, self._threshold)), None)
