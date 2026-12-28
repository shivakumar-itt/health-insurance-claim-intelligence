"""Display wording of a checked chat answer: internal codes, ISO dates and raw amounts in the form
a person would write them. Only the form changes, never the value."""

from __future__ import annotations

import re
from datetime import date
from typing import Final

_CODE = re.compile(r"\b[A-Z]+(?:_[A-Z]+)+\b")
_ISO_DATE = re.compile(r"(?<![\d-])\d{4}-\d{2}-\d{2}(?![\d-])")
# Amounts are stored with paise ("38000.00"). Only zero paise is rewritten, and never a percentage,
# so clause numbers such as 3.10 are left alone.
_AMOUNT = re.compile(
    r"(?:(?:₹|\bINR|\bRs\.?)\s*)?(?<![\d.,])(\d[\d,]*)\.00(?![\d.]\d|\d|\s*(?:%|per\s?cent))"
    r"(?:\s+rupees\b)?",
    re.IGNORECASE,
)
_INDIAN_GROUP = re.compile(r"(?<=\d)(?=(?:\d{2})+$)")
_LAST_GROUP: Final = 3


def readable(text: str) -> str:
    text = _CODE.sub(lambda match: match[0].replace("_", " ").lower(), text)
    text = _ISO_DATE.sub(_long_date, text)
    return _AMOUNT.sub(lambda match: f"₹{indian_digits(match[1].replace(',', ''))}", text)


def _long_date(match: re.Match[str]) -> str:
    try:
        day = date.fromisoformat(match[0])
    except ValueError:
        return match[0]
    return f"{day.day} {day:%B} {day.year}"


def indian_digits(digits: str) -> str:
    """Lakh grouping: "500000" -> "5,00,000"."""
    head, tail = digits[:-_LAST_GROUP], digits[-_LAST_GROUP:]
    return f"{_INDIAN_GROUP.sub(',', head)},{tail}" if head else tail
