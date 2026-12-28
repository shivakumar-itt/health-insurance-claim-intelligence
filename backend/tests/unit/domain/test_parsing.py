"""Parsing of values copied by the model. Ambiguous text parses to None (the rules abstain)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.domain.enums import FieldName, PolicyTermName
from app.domain.parsing import (
    parse_amount,
    parse_date,
    parse_day_count,
    parse_duration,
    parse_field_value,
    parse_percent,
    parse_term_value,
)
from app.domain.value_objects import Duration, Money, Percentage


class TestDates:
    def test_day_first(self) -> None:
        assert parse_date("03/04/2025", day_first=True) == date(2025, 4, 3)

    def test_month_first(self) -> None:
        assert parse_date("03/04/2025", day_first=False) == date(2025, 3, 4)

    def test_written_month(self) -> None:
        assert parse_date("1 March 2024", day_first=True) == date(2024, 3, 1)

    @pytest.mark.parametrize("text", ["", "not a date", "31/02/2025"])
    def test_unreadable_is_none(self, text: str) -> None:
        assert parse_date(text, day_first=True) is None


class TestAmounts:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("INR 5,00,000", "500000"),
            ("Rs. 2,500.50 per day", "2500.50"),
            ("5 lakh", "500000"),
            ("1.5 crore", "15000000"),
            ("5,00,000 (five lakh)", "500000"),
        ],
    )
    def test_parses(self, text: str, expected: str) -> None:
        assert parse_amount(text) == Money(Decimal(expected))

    @pytest.mark.parametrize("text", ["", "no amount", "2,000 or 3,000"])
    def test_missing_or_ambiguous_is_none(self, text: str) -> None:
        assert parse_amount(text) is None


class TestPercent:
    def test_parses(self) -> None:
        assert parse_percent("a co-payment of 10% applies") == Percentage(Decimal(10))
        assert parse_percent("20 per cent") == Percentage(Decimal(20))

    @pytest.mark.parametrize("text", ["ten", "10% or 20%", "150%"])
    def test_invalid_is_none(self, text: str) -> None:
        assert parse_percent(text) is None


class TestDuration:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("24 months", Duration.months(24)),
            ("2 years", Duration.months(24)),
            ("30 days", Duration.days(30)),
            ("24 (twenty four) months", Duration.months(24)),
            ("24 months (2 years)", Duration.months(24)),
        ],
    )
    def test_parses(self, text: str, expected: Duration) -> None:
        assert parse_duration(text) == expected

    @pytest.mark.parametrize("text", ["", "some time", "24 months or 36 months"])
    def test_missing_or_ambiguous_is_none(self, text: str) -> None:
        assert parse_duration(text) is None


def test_day_count() -> None:
    assert parse_day_count("4 days") == 4
    assert parse_day_count("4 or 5") is None


def test_field_dispatch_by_kind() -> None:
    assert parse_field_value(FieldName.PATIENT_NAME, "  Test   Person ", day_first=True) == (
        "Test Person"
    )
    assert parse_field_value(FieldName.ADMISSION_DATE, "02/01/2025", day_first=True) == date(
        2025, 1, 2
    )
    assert parse_field_value(FieldName.TOTAL_AMOUNT, "45,000", day_first=True) == Money.of(45000)
    assert parse_field_value(FieldName.LENGTH_OF_STAY_DAYS, "3", day_first=True) == 3
    assert parse_field_value(FieldName.DIAGNOSIS, "   ", day_first=True) is None


def test_term_dispatch_by_kind() -> None:
    assert parse_term_value(
        PolicyTermName.SPECIFIC_ILLNESS_WAITING_PERIOD, "24 months", day_first=True
    ) == Duration.months(24)
    assert parse_term_value(PolicyTermName.CO_PAYMENT_PERCENT, "10%", day_first=True) == (
        Percentage(Decimal(10))
    )
    assert parse_term_value(
        PolicyTermName.CONTINUOUS_COVER_SINCE, "01/04/2022", day_first=True
    ) == date(2022, 4, 1)
