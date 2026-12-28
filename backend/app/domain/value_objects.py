"""Immutable, self-validating value objects (pure Python; python-dateutil for month maths)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Generic, TypeVar

from dateutil.relativedelta import relativedelta

from app.core.errors import InvalidInputError
from app.domain.enums import DocumentType, RuleUnit, SourceKind

FIRST_PAGE: Final = 1
PAISE: Final = Decimal("0.01")
PERCENT_MIN: Final = Decimal(0)
PERCENT_MAX: Final = Decimal(100)
MONTHS_PER_YEAR: Final = 12

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class SourceRef:
    """Evidence location: a policy page, or a claim document and page."""

    kind: SourceKind
    document_type: DocumentType
    page: int
    document_id: str | None = None
    section: str | None = None

    def __post_init__(self) -> None:
        if self.page < FIRST_PAGE:
            msg = f"Source page must be {FIRST_PAGE} or more, got {self.page}"
            raise InvalidInputError(msg)
        is_policy = self.document_type is DocumentType.POLICY
        if (self.kind is SourceKind.POLICY) != is_policy:
            msg = "A POLICY source must point to the policy document, and only a POLICY source may"
            raise InvalidInputError(msg)

    @classmethod
    def policy_page(cls, page: int, section: str | None = None) -> SourceRef:
        return cls(SourceKind.POLICY, DocumentType.POLICY, page, section=section)

    @classmethod
    def document_page(
        cls, document_type: DocumentType, page: int, document_id: str | None = None
    ) -> SourceRef:
        return cls(SourceKind.DOCUMENT, document_type, page, document_id=document_id)


@dataclass(frozen=True, slots=True)
class Sourced(Generic[T]):
    """A fact together with where it was found."""

    value: T
    source: SourceRef


@dataclass(frozen=True, slots=True, order=True)
class Money:
    """A non-negative amount in Indian rupees, held to the paisa."""

    amount: Decimal

    def __post_init__(self) -> None:
        if not self.amount.is_finite() or self.amount < 0:
            msg = "Money must be a finite, non-negative amount"
            raise InvalidInputError(msg)
        object.__setattr__(self, "amount", self.amount.quantize(PAISE, rounding=ROUND_HALF_UP))

    @classmethod
    def zero(cls) -> Money:
        return cls(Decimal(0))

    @classmethod
    def of(cls, value: int | str | Decimal) -> Money:
        return cls(Decimal(value))

    def __add__(self, other: Money) -> Money:
        return Money(self.amount + other.amount)

    def minus_floor_zero(self, other: Money) -> Money:
        """Subtract, never going below zero."""
        return Money(max(self.amount - other.amount, Decimal(0)))

    def times(self, factor: Decimal) -> Money:
        return Money(self.amount * factor)

    def percent(self, rate: Percentage) -> Money:
        return Money(self.amount * rate.value / PERCENT_MAX)

    def is_zero(self) -> bool:
        return self.amount == 0


@dataclass(frozen=True, slots=True)
class Percentage:
    value: Decimal

    def __post_init__(self) -> None:
        if not self.value.is_finite() or not PERCENT_MIN <= self.value <= PERCENT_MAX:
            msg = f"Percentage must be between {PERCENT_MIN} and {PERCENT_MAX}"
            raise InvalidInputError(msg)


@dataclass(frozen=True, slots=True)
class DateRange:
    """Inclusive date range [start, end]."""

    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            msg = "Date range end is before its start"
            raise InvalidInputError(msg)

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


@dataclass(frozen=True, slots=True)
class Duration:
    """A period stated in whole months or whole days (as policies and rules state them)."""

    value: int
    unit: RuleUnit

    def __post_init__(self) -> None:
        if self.unit not in (RuleUnit.MONTHS, RuleUnit.DAYS):
            msg = f"A duration must be in MONTHS or DAYS, got {self.unit}"
            raise InvalidInputError(msg)
        if self.value < 0:
            msg = "A duration cannot be negative"
            raise InvalidInputError(msg)

    @classmethod
    def months(cls, value: int) -> Duration:
        return cls(value, RuleUnit.MONTHS)

    @classmethod
    def days(cls, value: int) -> Duration:
        return cls(value, RuleUnit.DAYS)

    def ends_after(self, start: date) -> date:
        """First date on which the duration counted from ``start`` is complete.

        Month arithmetic clamps to month end (31 Jan + 1 month = 28/29 Feb).
        """
        if self.unit is RuleUnit.MONTHS:
            return start + relativedelta(months=self.value)
        return start + relativedelta(days=self.value)


def completed_months(start: date, end: date) -> int:
    """Whole months elapsed from ``start`` to ``end`` (0 if ``end`` is not after ``start``)."""
    if end <= start:
        return 0
    delta = relativedelta(end, start)
    return delta.years * MONTHS_PER_YEAR + delta.months
