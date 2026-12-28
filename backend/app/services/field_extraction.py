"""Field and policy-term extraction: the model copies values with a page and a quote; code checks
that the quote is on that page and holds the value, then parses the value. Anything that fails a
check counts as missing (the rules then abstain), never as a guessed value."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel, ConfigDict

from app.core.logging import CONTEXT_KEY
from app.domain.entities import ExtractedField
from app.domain.enums import DocumentType, FieldName, PolicyTermName, PromptName
from app.domain.evidence import value_in_quote
from app.domain.parsing import TermValue, parse_field_value, parse_term_value
from app.domain.ports import AIService
from app.domain.value_objects import FIRST_PAGE, Sourced, SourceRef
from app.services.document_text import Located, TextChunk, locate_quote, marked_text, page_texts
from app.services.model_output import validated_output

logger = logging.getLogger(__name__)

NAME_SEPARATOR: Final = "\n"
POLICY_DOCUMENT_LABEL: Final = "POLICY (schedule and terms)"

# Builds the source of a value found at a location (policy page, or document page).
SourceFactory = Callable[[Located], SourceRef]


@dataclass(frozen=True, slots=True)
class ExtractionSettings:
    quote_threshold: float
    day_first: bool
    max_chars: int


@dataclass(frozen=True, slots=True)
class CopiedValue:
    """A value the model copied whose quote was found in the document and contains the value."""

    text: str
    located: Located


class _Item(BaseModel):
    model_config = ConfigDict(extra="ignore")

    field: str
    value: str | None = None
    page: int | None = None
    quote: str | None = None


class _Output(BaseModel):
    model_config = ConfigDict(extra="ignore")

    fields: list[_Item]


class FieldExtractor:
    def __init__(self, ai: AIService, settings: ExtractionSettings) -> None:
        self._ai = ai
        self._settings = settings

    @property
    def quote_threshold(self) -> float:
        return self._settings.quote_threshold

    # ------------------------------------------------------------ public

    def extract_fields(
        self,
        document_type: DocumentType,
        names: Sequence[FieldName],
        chunks: Sequence[TextChunk],
        source_for: SourceFactory,
        default_source: SourceRef,
    ) -> tuple[ExtractedField, ...]:
        """One entry per requested field; ``value=None`` (at ``default_source``) if not found."""
        copied = self.copy_values(document_type.value, [n.value for n in names], chunks)
        results: list[ExtractedField] = []
        for name in names:
            found = copied.get(name.value)
            value = (
                None
                if found is None
                else parse_field_value(name, found.text, day_first=self._settings.day_first)
            )
            source = default_source if found is None or value is None else source_for(found.located)
            results.append(ExtractedField(name, value, source))
        return tuple(results)

    def extract_terms(
        self,
        names: Sequence[PolicyTermName],
        chunks: Sequence[TextChunk],
        source_for: SourceFactory,
    ) -> dict[PolicyTermName, tuple[Sourced[TermValue], Located]]:
        """Policy terms that were found, checked and parsed (others are left out)."""
        copied = self.copy_values(POLICY_DOCUMENT_LABEL, [n.value for n in names], chunks)
        terms: dict[PolicyTermName, tuple[Sourced[TermValue], Located]] = {}
        for name in names:
            found = copied.get(name.value)
            if found is None:
                continue
            value = parse_term_value(name, found.text, day_first=self._settings.day_first)
            if value is not None:
                terms[name] = (Sourced(value, source_for(found.located)), found.located)
        return terms

    def copy_values(
        self, document_label: str, names: Sequence[str], chunks: Sequence[TextChunk]
    ) -> dict[str, CopiedValue]:
        if not names or not chunks:
            return {}
        pages = page_texts(chunks)
        output = self._ai.generate_json(
            PromptName.EXTRACT_FIELDS,
            {
                "document_type": document_label,
                "fields": NAME_SEPARATOR.join(names),
                "document_text": marked_text(pages, self._settings.max_chars),
            },
        )
        items = validated_output(_Output, output, "field extraction").fields
        copied: dict[str, CopiedValue] = {}
        rejected = 0
        for item in items:
            if item.field not in names or item.field in copied or item.value is None:
                continue
            checked = self._check(item, chunks)
            if checked is None:
                rejected += 1
            else:
                copied[item.field] = checked
        if rejected:
            logger.info(
                "Extracted values failed the evidence check",
                extra={CONTEXT_KEY: {"document": document_label, "rejected": rejected}},
            )
        return copied

    # ------------------------------------------------------------ checks

    def _check(self, item: _Item, chunks: Sequence[TextChunk]) -> CopiedValue | None:
        value, quote = (item.value or "").strip(), (item.quote or "").strip()
        if not value or not quote or item.page is None:
            return None
        threshold = self._settings.quote_threshold
        located = locate_quote(quote, item.page, chunks, threshold)
        if located is None or not value_in_quote(value, quote, threshold):
            return None
        return CopiedValue(value, located)


def document_source_factory(
    document_type: DocumentType, document_id: str | None
) -> tuple[SourceFactory, SourceRef]:
    """Sources on a claim document, and the document's first page for values not found."""

    def factory(located: Located) -> SourceRef:
        return SourceRef.document_page(document_type, located.page, document_id)

    return factory, SourceRef.document_page(document_type, FIRST_PAGE, document_id)


def policy_source(located: Located) -> SourceRef:
    return SourceRef.policy_page(located.page, located.section)


POLICY_DEFAULT_SOURCE: Final = SourceRef.policy_page(FIRST_PAGE)
