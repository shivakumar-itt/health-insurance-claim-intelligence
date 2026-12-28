"""Code checks on model output against the source text. Pure functions.

The model must back every value and explanation with a quote; these checks make sure the quote is
really in the cited text, the value is really in the quote, and an explanation adds no number
that the finding and its clause do not contain.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Final

from rapidfuzz import fuzz

_SPACE = re.compile(r"\s+")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_DIGIT_GROUP_SEPARATOR: Final = ","


def normalise(text: str) -> str:
    return _SPACE.sub(" ", text).strip().lower()


def quote_in_text(quote: str, text: str, threshold: float) -> bool:
    """True if ``quote`` appears in ``text`` (case/space-insensitive, small OCR noise allowed).

    The fuzzy match tolerates noise in words only: a quote with a number that is not in the text
    ("36 months" against "24 months") never matches.
    """
    needle, haystack = normalise(quote), normalise(text)
    if not needle or not haystack:
        return False
    if needle in haystack:
        return True
    return (
        len(needle) <= len(haystack)
        and not new_numbers(needle, (haystack,))
        and fuzz.partial_ratio(needle, haystack) >= threshold
    )


def value_in_quote(value: str, quote: str, threshold: float) -> bool:
    return quote_in_text(value, quote, threshold)


def _canonical_number(raw: str) -> str:
    """Digit-group commas and leading zeros removed: "5,00,000" = "500000", "03" = "3"."""
    digits = raw.replace(_DIGIT_GROUP_SEPARATOR, "")
    return digits.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    """Every number in ``text``, in canonical form (see ``_canonical_number``)."""
    return {_canonical_number(match) for match in _NUMBER.findall(text)}


def new_numbers(text: str, allowed_sources: Iterable[str]) -> set[str]:
    """Numbers in ``text`` that appear in none of ``allowed_sources``."""
    allowed: set[str] = set()
    for source in allowed_sources:
        allowed |= numbers_in(source)
    return numbers_in(text) - allowed
