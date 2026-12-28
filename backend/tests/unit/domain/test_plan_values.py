"""Cover amounts are read only where their size is written plainly."""

from __future__ import annotations

import pytest

from app.domain.plan_values import (
    AgeRange,
    age_range,
    ages_in,
    cover_amounts,
    cover_text,
    longest_wait_months,
    rupees_in,
)


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        ("5 Lakh", (500_000,)),
        ("5 / 7.5 / 10 Lakhs", (500_000, 750_000, 1_000_000)),
        ("5, 10 and 15 lacs up to 1 Crore", (500_000, 1_000_000, 1_500_000, 10_000_000)),
        ("Rs. 5,00,000 or 10,00,000", (500_000, 1_000_000)),
        ("INR 500000", (500_000,)),
        ("5L/10L", (500_000, 1_000_000)),
        ("Rs. 50,000 to Ten Lakhs(in multiples of 50,000)", (1_000_000,)),
        ("Twenty five lakhs or One Crore", (2_500_000, 10_000_000)),
        ("50,000 to 10 Lakhs", (1_000_000,)),
        ("1,50,000, 2 or 3 lakh", (150_000, 200_000, 300_000)),
        ("Ten members", ()),
        ("up to the sum insured", ()),
        ("5 or 10", ()),
        ("Rs. 2,000 a day for 30 days", ()),
    ],
)
def test_cover_amounts(text: str, amounts: tuple[int, ...]) -> None:
    assert cover_amounts(text) == amounts


@pytest.mark.parametrize(
    ("text", "ages"),
    [
        ("I am 45 and my wife is 42", (45, 42)),
        ("premium for a 60-year-old, 10 lakh cover", (60,)),
        ("cover of 5,00,000 for age 30?", (30,)),
        ("ReAssure 2.0 with 20% co-pay after 24 months", ()),
        ("Rs. 50 or ₹90 a day for 30 days", ()),
        ("in 2026, aged 150", ()),
    ],
)
def test_ages_in(text: str, ages: tuple[int, ...]) -> None:
    assert ages_in(text) == ages


@pytest.mark.parametrize(
    ("amount", "text"), [(50_000, "50000"), (750_000, "7.5 lakh"), (10_000_000, "1 crore")]
)
def test_cover_text(amount: int, text: str) -> None:
    assert cover_text(amount) == text


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        ("up to 20,000 a year", (20_000,)),
        ("15-20k", (15_000, 20_000)),
        ("25 thousand", (25_000,)),
        ("₹ 18000", (18_000,)),
        ("10 lakh", (1_000_000,)),
        ("1,50,000", (150_000,)),
        ("10,000 to 15 thousand", (10_000, 15_000)),
        ("we are 4 and I am 34", ()),
    ],
)
def test_rupees_people_write(text: str, amounts: tuple[int, ...]) -> None:
    assert rupees_in(text) == amounts


@pytest.mark.parametrize(
    ("text", "youngest", "oldest"),
    [
        ("18 years to 65 years", 18, 65),
        ("between 18 - 65 Years", 18, 65),
        ("Minimum: 18 years; Maximum: Lifelong", 18, None),
        ("18 years and above", 18, None),
        ("3 months up to 25 years", 0.25, 25),
    ],
)
def test_age_range(text: str, youngest: float, oldest: int | None) -> None:
    assert age_range(text) == AgeRange(youngest, oldest)


@pytest.mark.parametrize("text", ["As per policy", "65 years", ""])
def test_ages_that_are_not_plain_are_unknown(text: str) -> None:
    assert age_range(text) is None


def test_a_baby_counts_from_the_age_in_months() -> None:
    assert AgeRange(0.25, 25).includes(0)
    assert not AgeRange(1, 25).includes(0)


@pytest.mark.parametrize(
    ("text", "months"),
    [
        ("36 months of continuous cover", 36),
        ("3 years", 36),
        ("36 months, or 12 months with the optional cover", 36),
        ("30 days", 1),
        ("Not stated", None),
    ],
)
def test_longest_wait(text: str, months: int | None) -> None:
    assert longest_wait_months(text) == months
