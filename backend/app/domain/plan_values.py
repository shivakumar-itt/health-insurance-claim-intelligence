"""Turn words copied from plan documents into values that can be filtered. Pure functions."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

_LAKH: Final = 100_000
_CRORE: Final = 10_000_000
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
# "5 lakh", "5 / 7.5 / 10 Lakhs", "3, 4 and 5 lacs", "1 Crore": the unit covers the whole list.
_SCALED_LIST = re.compile(
    r"((?:\d+(?:\.\d+)?\s*(?:,|/|&|and|or|to|-)\s*)*\d+(?:\.\d+)?)\s*(lakhs?|lacs?|l|crores?|cr)\b",
    re.IGNORECASE,
)
# "5,00,000" or "500000"
_WRITTEN_OUT = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{2,3})*,\d{3}|\d{6,})(?!,?\d)")
_NUMBER_WORDS: Final = {
    word: str(number)
    for number, word in enumerate(
        ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), start=1
    )
} | {"fifteen": "15", "twenty": "20", "twenty five": "25", "fifty": "50"}
# "Ten Lakhs": number words count only right before a unit. Longer names are tried first.
_WORD_BEFORE_UNIT = re.compile(
    rf"\b({'|'.join(sorted(_NUMBER_WORDS, key=len, reverse=True))})"
    r"(?=\s*(?:lakhs?|lacs?|crores?)\b)",
    re.IGNORECASE,
)


def cover_amounts(text: str) -> tuple[int, ...]:
    """Cover amounts in rupees, ascending; only amounts whose size is written plainly."""
    text = _WORD_BEFORE_UNIT.sub(lambda match: _NUMBER_WORDS[match[1].lower()], text)
    found: set[int] = set()
    # Without the amounts written out, so that "50,000 to 10 lakh" is not a list in lakhs.
    for numbers, unit in _SCALED_LIST.findall(_WRITTEN_OUT.sub(";", text)):
        scale = _CRORE if unit.lower().startswith("c") else _LAKH
        found.update(round(float(number) * scale) for number in _NUMBER.findall(numbers))
    written = (int(number.replace(",", "")) for number in _WRITTEN_OUT.findall(text))
    found.update(amount for amount in written if amount >= _LAKH)
    return tuple(sorted(found))


_OLDEST: Final = 120
# "45", "aged 45", "45-year-old", but not "45 lakh", "45%", "45 months", "2.0" or "5,00,000".
_AGE = re.compile(
    r"(?<![\d.,\u20b9])(\d{1,3})(?![\d%])(?![.,]\d)"
    r"(?!\s*(?:lakhs?|lacs?|l|crores?|cr|k|thousand|per\s?cent|months?|days?|hours?|rupees|rs)\b)",
    re.IGNORECASE,
)
_RUPEES_BEFORE = re.compile(r"(?:\brs\.?|\binr|\u20b9)\s*$", re.IGNORECASE)


def ages_in(text: str) -> tuple[int, ...]:
    """Numbers in a question that may be ages, in the order written."""
    found = [
        int(match[1])
        for match in _AGE.finditer(text)
        if int(match[1]) <= _OLDEST and not _RUPEES_BEFORE.search(text[: match.start()])
    ]
    return tuple(dict.fromkeys(found))


def cover_text(amount: int) -> str:
    """The way a cover amount is said: "7.5 lakh", "1 crore"; smaller amounts as digits."""
    for scale, unit in ((_CRORE, "crore"), (_LAKH, "lakh")):
        if amount >= scale:
            return f"{amount / scale:g} {unit}"
    return str(amount)


_THOUSAND: Final = 1_000
_MONTHS_A_YEAR: Final = 12
_DAYS_A_YEAR: Final = 365
_SCALED_THOUSANDS = re.compile(
    r"((?:\d+(?:\.\d+)?\s*(?:,|/|&|and|or|to|-)\s*)*\d+(?:\.\d+)?)\s*(?:k|thousands?|hazaa?r)\b",
    re.IGNORECASE,
)
# "20000" or "20,000"; smaller numbers without a unit are not taken as rupees.
_PLAIN_RUPEES = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{2,3})*,\d{3}|\d{4,})(?!,?\d)")


def rupees_in(text: str) -> tuple[int, ...]:
    """Amounts a person wrote ("20k", "15,000", "10 lakh"), ascending."""
    found = set(cover_amounts(text))
    for numbers in _SCALED_THOUSANDS.findall(_PLAIN_RUPEES.sub(";", text)):
        found.update(round(float(number) * _THOUSAND) for number in _NUMBER.findall(numbers))
    found.update(int(number.replace(",", "")) for number in _PLAIN_RUPEES.findall(text))
    return tuple(sorted(found))


@dataclass(frozen=True, slots=True)
class AgeRange:
    youngest: float  # years
    oldest: float | None  # None: no upper limit

    def includes(self, age: int) -> bool:
        """``age`` is in completed years, so "3 months" includes a baby aged 0."""
        return age + 1 > self.youngest and (self.oldest is None or age <= self.oldest)


_TIME = re.compile(
    r"(\d+)\s*(?:(?:to|-|\u2013|and|/)\s*(\d+)\s*)?(days?|months?|years?|yrs?)\b", re.IGNORECASE
)
_NO_LIMIT = re.compile(
    r"\blife\s?-?(?:long|time)\b|\bno (?:upper |maximum |max |age )*limit|\bno (?:maximum|upper)\b",
    re.IGNORECASE,
)
_AT_LEAST = re.compile(
    r"\b(?:and above|or above|onwards|and over|minimum|at least)\b", re.IGNORECASE
)


def age_range(text: str) -> AgeRange | None:
    """Ages allowed to join, as widely as the words allow; None if they are not plain."""
    ages = sorted(_years(number, unit) for number, unit in _times(text))
    if not ages:
        return None
    if _NO_LIMIT.search(text):
        return AgeRange(ages[0], None)
    if ages[0] < ages[-1]:
        return AgeRange(ages[0], ages[-1])
    return AgeRange(ages[0], None) if _AT_LEAST.search(text) else None


def longest_wait_months(text: str) -> int | None:
    """The longest waiting period stated: a shorter one may need an extra payment."""
    waits = [_years(number, unit) * _MONTHS_A_YEAR for number, unit in _times(text)]
    return round(max(waits)) if waits else None


def _times(text: str) -> list[tuple[int, str]]:
    return [
        (int(number), unit.lower())
        for first, second, unit in _TIME.findall(text)
        for number in (first, second)
        if number
    ]


def _years(number: int, unit: str) -> float:
    if unit.startswith("d"):
        return number / _DAYS_A_YEAR
    return number / _MONTHS_A_YEAR if unit.startswith("m") else float(number)
