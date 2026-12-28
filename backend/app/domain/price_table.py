"""Read an insurer's price table from the text of its PDF pages. Pure functions, no AI.

A table is a heading line, a line of cover amounts, then one line per age or age band with one
price per cover amount. A table that breaks this pattern is refused as a whole: a price in the
wrong column would be worse than no price.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from itertools import pairwise
from typing import Final

from app.core.errors import UnreadableDocumentError
from app.domain.plans import PriceRow

LAKH: Final = 100_000
LAKHS_IN_A_CRORE: Final = 100
COVER_STEP: Final = 10_000  # cover amounts are multiples of this; ages and prices are not
OLDEST_AGE: Final = 130
MIN_COLUMNS: Final = 2
NOT_OFFERED: Final = "-"

_SPACE = re.compile(r"\s+")
_COVER_WITH_UNIT = re.compile(r"\b(\d+(?:\.\d+)?) (lakhs?|lacs?|crores?)\b", re.IGNORECASE)
_COVER_IN_LAKHS = re.compile(r"^(\d+(?:\.\d+)?)L$", re.IGNORECASE)
_UNITS_LINE = re.compile(r"^(?:lakhs?|lacs?)(?: (?:lakhs?|lacs?))*$", re.IGNORECASE)
_WHOLE_NUMBER = re.compile(r"^\d[\d,]*$")
_ROW = re.compile(
    r"^(?P<age><=\s*\d+|(?:>=?|above)\s*\d+|\d+\s*days?(?:\s*-\s*\d+(?:\s*yrs?)?)?|\d+\s*m\s*-\s*\d+\s*Y?|\d+(?:\.\d+)?\s*Y?\s*-\s*\d+\s*Y?|\d+\s*Y?\s*\+|\d+)"
    r"\s+(?P<amounts>(?:-|\d[\d,]*)(?:\s+(?:-|\d[\d,]*))+)$",
    re.IGNORECASE,
)
# An age band that stands alone: "0-17" (its prices follow, one per line) or "91 days -".
_ROW_START = re.compile(r"^(?:\d+\s*-\s*\d+|>=?\s*\d+|\d+\s*days?\s*-)$", re.IGNORECASE)
_AMOUNTS = re.compile(r"^(?:-|\d[\d,]*)(?: (?:-|\d[\d,]*))*$")
_AGE_IN_WORDS = re.compile(
    r"(\d+ months? to (?P<until>\d+)|\d+\s*-\s*\d+|above \d+) years?", re.IGNORECASE
)
_AGE_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def read_price_table(
    pages: Sequence[str],
    start_after: str,
    table_on_page: int | None = None,
    columns: tuple[int, int] | None = None,
) -> tuple[int, tuple[int, ...], tuple[PriceRow, ...]]:
    """(page number, cover amounts, rows) of the first table after the ``start_after`` heading.

    ``table_on_page`` is for documents whose titles do not stand above their tables in the file's
    text: tables are then counted from the top of the first page that has the heading.
    ``columns`` (first and last, counted from 1) is for tables that hold several products.
    Raise UnreadableDocumentError if the table is not there or does not follow the pattern.
    """
    cut = slice(None) if columns is None else slice(columns[0] - 1, columns[1])
    if table_on_page is None:
        lines = _lines_after(pages, start_after)
    else:
        lines = _lines_from_page_with(pages, start_after)
        for _ in range(table_on_page - 1):
            _header(lines, cut)
    page, covers = _header(lines, cut)
    rows: list[PriceRow] = []
    for line in _whole_rows(lines, len(covers)):
        row = _row(line, len(covers), cut)
        if row is not None:
            rows.append(row)
            if row.age_to is None:  # "75 and above" is the last line of a table
                break
        elif rows and _covers(line, cut):  # the next table has started
            break
    return page, covers[cut], _checked(rows)


def read_price_columns(
    pages: Sequence[str], start_after: str
) -> tuple[int, tuple[int, ...], tuple[PriceRow, ...]]:
    """Like ``read_price_table``, for a file whose text runs down the columns of the table: all the
    ages first ("21-25 Years"), then each cover amount followed by its price for every age."""
    page = 0
    words: list[str] = []
    numbers: list[int] = []
    for number, line in _lines_after(pages, start_after):
        if _WHOLE_NUMBER.match(line):
            page = page or number
            numbers.append(_number(line))
        elif numbers and line:  # the text below the table
            break
        else:
            words.append(line)
    ages = [_age_in_words(match) for match in _AGE_IN_WORDS.finditer(" ".join(words))]
    height = len(ages) + 1
    columns = [numbers[start : start + height] for start in range(0, len(numbers), height)]
    covers = tuple(column[0] for column in columns)
    even = bool(ages) and len(numbers) % height == 0 and len(covers) >= MIN_COLUMNS
    rising = all(low < high for low, high in pairwise(covers))
    if not even or not rising or any(cover % COVER_STEP for cover in covers):
        msg = "The columns do not each have a cover amount and one price for every age"
        raise UnreadableDocumentError(msg)
    prices = zip(*(column[1:] for column in columns), strict=True)
    rows = [PriceRow(*age, amounts) for age, amounts in zip(ages, prices, strict=True)]
    return page, covers, _checked(rows)


def _age_in_words(match: re.Match[str]) -> tuple[int, int | None]:
    if match["until"]:  # "3 Months to 20" starts before the first birthday
        return 0, int(match["until"])
    return _ages(match[1])


def _whole_rows(lines: Iterator[tuple[int, str]], width: int) -> Iterator[str]:
    """The lines, with rows that the file's text breaks over several lines put together."""
    row = ""
    for _, line in lines:
        if row and not line:
            continue
        if row and _AMOUNTS.match(line):
            row = f"{row} {line}"
            match = _ROW.match(row)
            if match and len(match["amounts"].split()) >= width:
                yield row
                row = ""
            continue
        if row:  # other text cuts the row: pass it on as it is, to be refused
            yield row
            row = ""
        if _ROW_START.match(line):
            row = line
        else:
            yield line
    if row:
        yield row


def _lines_from_page_with(pages: Sequence[str], heading: str) -> Iterator[tuple[int, str]]:
    wanted = _tidy(heading).lower()
    found = False
    for number, page in enumerate(pages, start=1):
        lines = [_tidy(raw) for raw in page.splitlines()]
        found = found or any(wanted in line.lower() for line in lines)
        if found:
            yield from ((number, line) for line in lines)
    if not found:
        raise UnreadableDocumentError(_no_heading(heading))


def _lines_after(pages: Sequence[str], heading: str) -> Iterator[tuple[int, str]]:
    wanted = _tidy(heading).lower()
    found = False
    for number, page in enumerate(pages, start=1):
        for raw in page.splitlines():
            line = _tidy(raw)
            if found:
                yield number, line
            elif wanted in line.lower():
                found = True
    if not found:
        raise UnreadableDocumentError(_no_heading(heading))


def _no_heading(heading: str) -> str:
    return f"The heading '{heading}' is not in the document"


def _header(lines: Iterator[tuple[int, str]], cut: slice) -> tuple[int, tuple[int, ...]]:
    previous = ""
    for page, line in lines:
        covers = _covers(line, cut) or _covers(_with_units(previous, line), cut)
        if covers:
            return page, covers
        previous = line
    msg = "No line of cover amounts follows the heading"
    raise UnreadableDocumentError(msg)


def _with_units(amounts: str, units: str) -> str:
    """Join "50,000 1 1.5" and "Lakh Lakhs" below it into "50,000 1L 1.5L"."""
    if not _UNITS_LINE.match(units):
        return ""
    tokens, count = amounts.split(), len(units.split())
    if count > len(tokens):
        return ""
    return " ".join([*tokens[:-count], *(f"{token}L" for token in tokens[-count:])])


def _covers(line: str, cut: slice) -> tuple[int, ...]:
    """Cover amounts of a header such as "Age Band 1,00,000 2,00,000" or "Band/SI 2L 1 Crore".

    All of them are returned, but only those inside ``cut`` have to rise.
    """
    amounts = [_cover(token) for token in _COVER_WITH_UNIT.sub(_in_lakhs, line).split()]
    while amounts and amounts[0] is None:
        amounts.pop(0)
    covers = [amount for amount in amounts if amount is not None]
    wanted = covers[cut]
    rising = all(low < high for low, high in pairwise(wanted))
    enough = len(wanted) >= MIN_COLUMNS and (cut.stop is None or len(covers) >= cut.stop)
    complete = len(covers) == len(amounts) and enough
    return tuple(covers) if complete and rising else ()


def _in_lakhs(match: re.Match[str]) -> str:
    """ "1 Crore" becomes "100.0L"."""
    in_crores = match[2].lower().startswith("c")
    return f"{float(match[1]) * (LAKHS_IN_A_CRORE if in_crores else 1)}L"


def _cover(token: str) -> int | None:
    lakhs = _COVER_IN_LAKHS.match(token)
    if lakhs:
        return round(float(lakhs[1]) * LAKH)
    if _WHOLE_NUMBER.match(token):
        amount = _number(token)
        return amount if amount > 0 and amount % COVER_STEP == 0 else None
    return None


def _row(line: str, width: int, cut: slice) -> PriceRow | None:
    match = _ROW.match(line)
    if match is None:
        return None
    age_from, age_to = _ages(match["age"])
    if max(age_from, age_to or 0) > OLDEST_AGE:
        return None
    amounts = tuple(
        None if token == NOT_OFFERED else _number(token) for token in match["amounts"].split()
    )
    if len(amounts) != width:
        msg = f"The line for age {match['age']} has {len(amounts)} prices, not {width}"
        raise UnreadableDocumentError(msg)
    return PriceRow(age_from, age_to, amounts[cut])


def _ages(label: str) -> tuple[int, int | None]:
    # "0.25 - 18" starts at three months, so at age 0.
    numbers = [int(float(number)) for number in _AGE_NUMBER.findall(label)]
    if label.startswith("<="):
        return 0, numbers[0]
    if label.lower().startswith("above"):
        return numbers[0] + 1, None
    # Insurers print ">75" after "71-75" but also ">81" after "76-80", so the line before decides
    # where it starts: see _checked.
    if label.startswith(">") or label.endswith("+"):
        return numbers[0], None
    # "3m-18Y", "91days-17yrs" and "91 days" start before the first birthday, so at age 0.
    in_months_or_days = re.match(r"\d+\s*[md]", label, re.IGNORECASE)
    if "-" in label:
        return (0 if in_months_or_days else numbers[0]), numbers[1]
    if in_months_or_days:
        return 0, 0
    return numbers[0], numbers[0]


def _checked(rows: Sequence[PriceRow]) -> tuple[PriceRow, ...]:
    if not rows:
        msg = "The table has no lines of prices"
        raise UnreadableDocumentError(msg)
    checked = [rows[0]]
    for row in rows[1:]:
        previous_end = checked[-1].age_to
        current = row
        # "71Y-75Y" followed by "75Y +": 75 belongs to the band, so the last line starts at 76.
        if row.age_to is None and row.age_from == previous_end:
            current = PriceRow(row.age_from + 1, None, row.amounts)
        if previous_end is None or current.age_from != previous_end + 1:
            msg = f"The table skips or repeats an age near {row.age_from}"
            raise UnreadableDocumentError(msg)
        checked.append(current)
    for row in checked:
        offered = [amount for amount in row.amounts if amount is not None]
        if any(low > high for low, high in pairwise(offered)):
            msg = f"The prices for age {row.age_from} fall as the cover rises"
            raise UnreadableDocumentError(msg)
    return tuple(checked)


def _number(token: str) -> int:
    return int(token.replace(",", ""))


def _tidy(line: str) -> str:
    return _SPACE.sub(" ", line).strip()
