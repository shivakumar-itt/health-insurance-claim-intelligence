from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import InvalidInputError
from app.domain.enums import DocumentType, RuleUnit, SourceKind
from app.domain.value_objects import (
    DateRange,
    Duration,
    Money,
    Percentage,
    SourceRef,
    completed_months,
)


class TestSourceRef:
    def test_policy_page_factory(self) -> None:
        ref = SourceRef.policy_page(12, "Waiting periods")
        assert (ref.kind, ref.document_type, ref.page, ref.section) == (
            SourceKind.POLICY,
            DocumentType.POLICY,
            12,
            "Waiting periods",
        )

    def test_document_page_factory(self) -> None:
        ref = SourceRef.document_page(DocumentType.HOSPITAL_BILL, 2, "doc-1")
        assert ref.kind is SourceKind.DOCUMENT
        assert ref.document_id == "doc-1"

    @pytest.mark.parametrize("page", [0, -1])
    def test_page_must_be_positive(self, page: int) -> None:
        with pytest.raises(InvalidInputError, match="page"):
            SourceRef.policy_page(page)

    def test_policy_kind_must_point_to_policy(self) -> None:
        with pytest.raises(InvalidInputError):
            SourceRef(SourceKind.POLICY, DocumentType.HOSPITAL_BILL, 1)

    def test_document_kind_must_not_point_to_policy(self) -> None:
        with pytest.raises(InvalidInputError):
            SourceRef(SourceKind.DOCUMENT, DocumentType.POLICY, 1)


class TestMoney:
    def test_rounds_to_paisa_half_up(self) -> None:
        assert Money.of("10.005").amount == Decimal("10.01")

    @pytest.mark.parametrize("bad", [Decimal(-1), Decimal("NaN"), Decimal("Infinity")])
    def test_rejects_negative_and_non_finite(self, bad: Decimal) -> None:
        with pytest.raises(InvalidInputError):
            Money(bad)

    def test_arithmetic(self) -> None:
        assert Money.of(100) + Money.of(50) == Money.of(150)
        assert Money.of(100).minus_floor_zero(Money.of(150)) == Money.zero()
        assert Money.of(100).times(Decimal(3)) == Money.of(300)
        assert Money.of(60000).percent(Percentage(Decimal(10))) == Money.of(6000)

    def test_ordering(self) -> None:
        assert Money.of(1) < Money.of(2)
        assert min(Money.of(5), Money.of(3)) == Money.of(3)


class TestPercentage:
    @pytest.mark.parametrize("value", ["-0.01", "100.01"])
    def test_out_of_range(self, value: str) -> None:
        with pytest.raises(InvalidInputError):
            Percentage(Decimal(value))

    @pytest.mark.parametrize("value", ["0", "100"])
    def test_bounds_inclusive(self, value: str) -> None:
        assert Percentage(Decimal(value)).value == Decimal(value)


class TestDateRange:
    def test_end_before_start_rejected(self) -> None:
        with pytest.raises(InvalidInputError):
            DateRange(date(2026, 1, 2), date(2026, 1, 1))

    def test_contains_is_inclusive(self) -> None:
        period = DateRange(date(2026, 1, 1), date(2026, 12, 31))
        assert period.contains(date(2026, 1, 1))
        assert period.contains(date(2026, 12, 31))
        assert not period.contains(date(2027, 1, 1))


class TestDuration:
    def test_month_end_is_clamped(self) -> None:
        assert Duration.months(1).ends_after(date(2025, 1, 31)) == date(2025, 2, 28)
        assert Duration.months(1).ends_after(date(2024, 1, 31)) == date(2024, 2, 29)

    def test_days(self) -> None:
        assert Duration.days(30).ends_after(date(2026, 1, 1)) == date(2026, 1, 31)

    def test_rejects_other_units(self) -> None:
        with pytest.raises(InvalidInputError):
            Duration(1, RuleUnit.PERCENT)

    def test_rejects_negative(self) -> None:
        with pytest.raises(InvalidInputError):
            Duration.months(-1)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        (date(2025, 1, 5), date(2026, 3, 10), 14),
        (date(2025, 1, 5), date(2025, 2, 4), 0),
        (date(2025, 1, 5), date(2025, 2, 5), 1),
        (date(2025, 1, 31), date(2025, 2, 27), 0),
        (date(2025, 1, 31), date(2025, 2, 28), 1),  # month end clamps, like Duration
        (date(2026, 1, 1), date(2026, 1, 1), 0),
        (date(2026, 1, 1), date(2025, 1, 1), 0),
    ],
)
def test_completed_months(start: date, end: date, expected: int) -> None:
    assert completed_months(start, end) == expected


@pytest.mark.parametrize("start", [date(2024, 1, 31), date(2025, 1, 31), date(2024, 2, 29)])
@pytest.mark.parametrize("months", [1, 13, 24, 36, 60])
def test_completed_months_agrees_with_duration_end(start: date, months: int) -> None:
    """'Completed months' and 'eligible from' must never disagree, including at month ends."""
    end = Duration.months(months).ends_after(start)
    assert completed_months(start, end) == months
