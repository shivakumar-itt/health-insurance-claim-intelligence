"""Turn text copied by the language model into typed values. Pure functions.

The model copies values exactly as written; code parses them. Anything ambiguous (two different
numbers, an unparseable date) parses to ``None``, which the rules treat as missing: the system
abstains rather than guesses.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Final

from dateutil import parser as date_parser

from app.domain.entities import FieldValue
from app.domain.enums import FieldKind, FieldName, PolicyTermName, RuleUnit, TermKind
from app.domain.rules.cross_document import FIELD_KINDS
from app.domain.value_objects import MONTHS_PER_YEAR, Duration, Money, Percentage

TermValue = date | Money | Percentage | Duration

TERM_KINDS: Final[Mapping[PolicyTermName, TermKind]] = MappingProxyType(
    {
        PolicyTermName.CONTINUOUS_COVER_SINCE: TermKind.DATE,
        PolicyTermName.SUM_INSURED: TermKind.AMOUNT,
        PolicyTermName.ROOM_RENT_LIMIT_PER_DAY: TermKind.AMOUNT,
        PolicyTermName.CO_PAYMENT_PERCENT: TermKind.PERCENT,
        PolicyTermName.SUB_LIMIT: TermKind.AMOUNT,
        PolicyTermName.INITIAL_WAITING_PERIOD: TermKind.DURATION,
        PolicyTermName.SPECIFIC_ILLNESS_WAITING_PERIOD: TermKind.DURATION,
        PolicyTermName.PRE_EXISTING_DISEASE_WAITING_PERIOD: TermKind.DURATION,
    }
)

# Indian numbering words: a notation, not policy.
_SCALE_WORDS: Final = MappingProxyType({"lakh": Decimal(100_000), "crore": Decimal(10_000_000)})
_AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakh|crore)?", re.IGNORECASE)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per\s*cent|percent)", re.IGNORECASE)
# "24 months", "2 years", "30 days", "24 (twenty four) months"
_DURATION = re.compile(r"(\d+)\s*(?:\([^)]*\)\s*)?(day|month|year)s?\b", re.IGNORECASE)
_INTEGER = re.compile(r"\d+")
_DAY_UNIT: Final = "day"
_YEAR_UNIT: Final = "year"


def _single(values: set[object]) -> object | None:
    """The one distinct value found, or ``None`` if there were none or several."""
    return next(iter(values)) if len(values) == 1 else None


def parse_date(text: str, *, day_first: bool) -> date | None:
    try:
        return date_parser.parse(text.strip(), dayfirst=day_first).date()
    except (ValueError, OverflowError):
        return None


def parse_amount(text: str) -> Money | None:
    found: set[object] = set()
    for number, scale in _AMOUNT.findall(text):
        try:
            value = Decimal(number.replace(",", ""))
        except InvalidOperation:
            continue
        found.add(value * _SCALE_WORDS[scale.lower()] if scale else value)
    amount = _single(found)
    return Money(amount) if isinstance(amount, Decimal) else None


def parse_percent(text: str) -> Percentage | None:
    value = _single({Decimal(match) for match in _PERCENT.findall(text)})
    if not isinstance(value, Decimal) or value > Decimal(100):
        return None
    return Percentage(value)


def parse_duration(text: str) -> Duration | None:
    found: set[object] = set()
    for number, unit in _DURATION.findall(text):
        amount, kind = int(number), unit.lower()
        if kind == _DAY_UNIT:
            found.add((amount, RuleUnit.DAYS))
        else:
            found.add((amount * MONTHS_PER_YEAR if kind == _YEAR_UNIT else amount, RuleUnit.MONTHS))
    single = _single(found)
    if not isinstance(single, tuple):
        return None
    amount, unit = single
    return Duration.days(amount) if unit is RuleUnit.DAYS else Duration.months(amount)


def parse_day_count(text: str) -> int | None:
    value = _single({int(match) for match in _INTEGER.findall(text)})
    return value if isinstance(value, int) else None


def _text(value: str) -> str | None:
    cleaned = " ".join(value.split())
    return cleaned or None


def parse_field_value(name: FieldName, text: str, *, day_first: bool) -> FieldValue | None:
    """Parse a claim-paper field according to its kind (names and text are only tidied)."""
    parsers: Mapping[FieldKind, Callable[[str], FieldValue | None]] = {
        FieldKind.PERSON_NAME: _text,
        FieldKind.IDENTIFIER: _text,
        FieldKind.FREE_TEXT: _text,
        FieldKind.DATE: lambda raw: parse_date(raw, day_first=day_first),
        FieldKind.AMOUNT: parse_amount,
        FieldKind.DAY_COUNT: parse_day_count,
    }
    return parsers[FIELD_KINDS[name]](text)


def parse_term_value(name: PolicyTermName, text: str, *, day_first: bool) -> TermValue | None:
    parsers: Mapping[TermKind, Callable[[str], TermValue | None]] = {
        TermKind.DATE: lambda raw: parse_date(raw, day_first=day_first),
        TermKind.AMOUNT: parse_amount,
        TermKind.PERCENT: parse_percent,
        TermKind.DURATION: parse_duration,
    }
    return parsers[TERM_KINDS[name]](text)
