"""Insurance plans shown on the website: what was read from the insurer's own documents."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class PlanVersionStatus(StrEnum):
    DRAFT = "DRAFT"  # read from the documents, waiting for approval
    APPROVED = "APPROVED"  # shown to visitors; at most one per plan
    REPLACED = "REPLACED"  # approved earlier; kept so that it can be restored


@dataclass(frozen=True, slots=True)
class PlanDocument:
    key: str
    title: str
    url: str
    content_hash: str
    page_count: int


@dataclass(frozen=True, slots=True)
class PlanFact:
    """One detail, copied from the document together with the words that prove it."""

    code: str
    value: str
    quote: str
    document: str
    page: int


@dataclass(frozen=True, slots=True)
class PriceRow:
    age_from: int
    age_to: int | None  # None: this age and above
    amounts: tuple[int | None, ...]  # rupees a year, one per cover amount; None: not offered


@dataclass(frozen=True, slots=True)
class PriceTable:
    label: str
    applies_to: str
    gst_included: bool | None  # None: the document does not say
    document: str
    page: int
    covers: tuple[int, ...]
    rows: tuple[PriceRow, ...]

    def amount(self, age: int, cover: int) -> int | None:
        if cover not in self.covers:
            return None
        column = self.covers.index(cover)
        for row in self.rows:
            if row.age_from <= age and (row.age_to is None or age <= row.age_to):
                return row.amounts[column]
        return None


@dataclass(frozen=True, slots=True)
class PlanContent:
    """Everything read from one set of documents."""

    uins: tuple[str, ...]  # product codes printed in the documents
    documents: tuple[PlanDocument, ...]
    facts: tuple[PlanFact, ...]
    price_tables: tuple[PriceTable, ...]
    problems: tuple[str, ...] = ()  # for the person who approves; never shown to visitors


@dataclass(frozen=True, slots=True)
class PlanSourceRef:
    """Where an answer about a plan comes from: a page of an insurer's document."""

    plan_id: str
    plan: str
    insurer: str
    document: str  # its title
    url: str
    page: int | None = None  # None: the document as a whole


@dataclass(frozen=True, slots=True)
class PlanVersion:
    id: uuid.UUID
    plan_id: str
    status: PlanVersionStatus
    settings_version: str  # which reading instructions produced it
    content: PlanContent
    created_at: datetime
    checked_at: datetime  # when the insurer's documents were last seen to be the same
    approved_at: datetime | None = None
