"""Price tables are read exactly or refused. The tables are invented; their layouts copy the kinds
insurers publish (one age per line, age bands, "2L" headers, floater tables with gaps)."""

from __future__ import annotations

import pytest

from app.core.errors import UnreadableDocumentError
from app.domain.plans import PriceRow, PriceTable
from app.domain.price_table import read_price_columns, read_price_table

SINGLE_AGES = (
    "Example Plan - Premium Chart Zone 1\nZone 1 (Excluding GST)\nAge \nBand/SI 2L 3L\n"
    "0 100 200\n1 110 210",
    "UIN: EXAMPLE Page 2 of 2\n2\n2 120 220\n>= 3 130 230\nExtra cover\n<50 444 999\n"
    "Zone2:Rest\nBand/SI 2L 3L\n0 90 190\n>=1 95 195",
)
BANDS = (
    "Premium Chart\nAge Band 1,00,000 10,00,000 \n3m-18Y - - \n19Y-35Y 1,775 14,501 \n"
    "36Y-75Y 2,025 15,238 \n75Y + 10,807 1,28,906 \nAge Band 1,00,000 10,00,000 \n19Y-35Y 1 2",
)


def test_reads_one_age_per_line_across_pages() -> None:
    page, covers, rows = read_price_table(SINGLE_AGES, "zone 1 (excluding gst)")
    assert (page, covers) == (1, (200_000, 300_000))
    assert rows == (
        PriceRow(0, 0, (100, 200)),
        PriceRow(1, 1, (110, 210)),
        PriceRow(2, 2, (120, 220)),
        PriceRow(3, None, (130, 230)),
    )


def test_starts_at_the_named_table() -> None:
    page, _, rows = read_price_table(SINGLE_AGES, "Zone2:Rest")
    assert page == 2
    assert rows == (PriceRow(0, 0, (90, 190)), PriceRow(1, None, (95, 195)))


def test_reads_bands_gaps_and_a_shared_boundary_age() -> None:
    _, covers, rows = read_price_table(BANDS, "Premium Chart")
    assert covers == (100_000, 1_000_000)
    assert rows[0] == PriceRow(0, 18, (None, None))
    assert rows[-1] == PriceRow(76, None, (10_807, 128_906))


def test_reads_units_on_their_own_line() -> None:
    text = (
        "Amounts in INR\nAge Band Sum Insured\n50,000 1 1.5 10\nLakh Lakhs Lakhs\n"
        "0.25 - 18 930 1,564 1,977 4,858\n19 - 75 1,320 2,343 3,010 7,654\n75+ 1 2 3 4\n"
        "Single Member Premium\nAge Band Sum Insured\n50,000 1 1.5 10\n"
        "Lakh Lakhs Lakhs\n19 - 75 9 9 9 9"
    )
    _, covers, rows = read_price_table([text], "Amounts in INR")
    assert covers == (50_000, 100_000, 150_000, 1_000_000)
    assert rows == (
        PriceRow(0, 18, (930, 1_564, 1_977, 4_858)),
        PriceRow(19, 75, (1_320, 2_343, 3_010, 7_654)),
        PriceRow(76, None, (1, 2, 3, 4)),
    )


def test_reads_plain_numbers_and_first_band() -> None:
    _, covers, rows = read_price_table(
        ["Annual\nAge 50000 100000\n<=35 2238 3626\n36-45 2351 3805"], "Annual"
    )
    assert covers == (50_000, 100_000)
    assert rows == (PriceRow(0, 35, (2238, 3626)), PriceRow(36, 45, (2351, 3805)))


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("Other\nAge 1L 2L\n0 1 2", "heading"),
        ("Chart\nno header here\n0 1 2", "cover amounts"),
        ("Chart\n1\nLakh Lakhs\n0 1 2", "cover amounts"),
        ("Chart\nAge 1L 2L\nnothing", "no lines of prices"),
        ("Chart\nAge 1L 2L\n0 10 20\n1 10 20 30", "3 prices, not 2"),
        ("Chart\nAge 1L 2L\n0 10 20\n2 10 20", "skips or repeats"),
        ("Chart\nAge 1L 2L\n0 10 20\n0 10 20", "skips or repeats"),
        ("Chart\nAge 1L 2L\n0 20 10", "fall as the cover rises"),
    ],
)
def test_refuses_a_table_it_cannot_trust(text: str, message: str) -> None:
    with pytest.raises(UnreadableDocumentError, match=message):
        read_price_table([text], "Chart")


def test_reads_ages_in_days_and_above_an_age() -> None:
    text = (
        "Chart Zone A\nAge Band / SI 5,00,000 10,00,000\nIndividual\n91days-17yrs 5 6\n"
        "18-59 7 8\n60 7 8\n61-80 9 10\nAbove 80 11 12\n1A+1C\n18-35 1 2"
    )
    _, _, rows = read_price_table([text], "Zone A")
    assert [(row.age_from, row.age_to) for row in rows] == [
        (0, 17),
        (18, 59),
        (60, 60),
        (61, 80),
        (81, None),
    ]


TITLES_LAST = (
    "Contents",
    "Age 1L 2L\n0-17 1 2\n18+ 3 4\nAge 1L 2L\n0-17 5 6\n18-59 7 8\nBronze\nSilver\nZONE-1",
    "60+ 9 10\nAge 1L 2L\n0+ 11 12\nGold",
)


def test_counts_tables_from_the_page_when_titles_do_not_stand_above_them() -> None:
    first = read_price_table(TITLES_LAST, "ZONE-1", table_on_page=1)
    assert first == (2, (100_000, 200_000), (PriceRow(0, 17, (1, 2)), PriceRow(18, None, (3, 4))))
    page, _, rows = read_price_table(TITLES_LAST, "ZONE-1", table_on_page=2)
    assert (page, rows[0], rows[-1]) == (2, PriceRow(0, 17, (5, 6)), PriceRow(60, None, (9, 10)))
    page, _, rows = read_price_table(TITLES_LAST, "ZONE-1", table_on_page=3)
    assert (page, rows) == (3, (PriceRow(0, None, (11, 12)),))


@pytest.mark.parametrize(("heading", "table"), [("ZONE-1", 4), ("ZONE-9", 1)])
def test_refuses_a_table_that_is_not_there(heading: str, table: int) -> None:
    with pytest.raises(UnreadableDocumentError):
        read_price_table(TITLES_LAST, heading, table_on_page=table)


def test_a_misprinted_line_of_prices_is_not_a_line_of_cover_amounts() -> None:
    text = (
        "Rate card\nAge 300000 400000 500000\nZone 1 9,588 10,096 11,644\n18+ 1 2 3\n"
        "Age 300000 400000 500000\n0-17 1 2 3\n18+ 4 5 6"
    )
    _, _, rows = read_price_table([text], "Rate card", table_on_page=2)
    assert rows[0] == PriceRow(0, 17, (1, 2, 3))


def test_amount_for_an_age_and_cover() -> None:
    _, covers, rows = read_price_table(BANDS, "Premium Chart")
    table = PriceTable("All India", "One person", False, "chart", 1, covers, rows)
    assert table.amount(35, 1_000_000) == 14_501
    assert table.amount(75, 100_000) == 2_025
    assert table.amount(90, 100_000) == 10_807
    assert table.amount(10, 100_000) is None  # not offered at this age
    assert table.amount(35, 200_000) is None  # not a cover amount of this table


def test_reads_cover_amounts_written_with_their_units() -> None:
    text = "Zone 2\nAge\nBand/SI 7.5 Lakh 75 Lakhs 1 Crore 2 Crore\n0-35 1 2 3 4\n36-120 5 6 7 8"
    _, covers, rows = read_price_table([text], "Zone 2")
    assert covers == (750_000, 7_500_000, 10_000_000, 20_000_000)
    assert rows[-1] == PriceRow(36, 120, (5, 6, 7, 8))


@pytest.mark.parametrize(
    ("last_band", "last_line", "starts_at"),
    [("18-75", ">75", 76), ("18-80", "> 80", 81), ("18-80", ">81", 81)],
)
def test_reads_a_last_line_that_starts_with_more_than(
    last_band: str, last_line: str, starts_at: int
) -> None:
    text = f"Chart\nAge 1L 2L\n0-17 1 2\n{last_band} 3 4\n{last_line} 5 6\n0-17 9 9"
    _, _, rows = read_price_table([text], "Chart")
    assert rows[-1] == PriceRow(starts_at, None, (5, 6))


def test_an_age_in_days_alone_is_the_first_year() -> None:
    _, _, rows = read_price_table(["Chart\nAge 1L 2L\n91 days 1 2\n1 3 4\n2+ 5 6"], "Chart")
    assert [(row.age_from, row.age_to) for row in rows] == [(0, 0), (1, 1), (2, None)]


def test_joins_an_age_band_broken_over_two_lines() -> None:
    text = "Chart\nSum\nInsured\n1 Lakh 2 Lakhs\n91 days -\n17 1,000 2,000\n18+ 3,000 4,000"
    _, _, rows = read_price_table([text], "Chart")
    assert rows == (PriceRow(0, 17, (1_000, 2_000)), PriceRow(18, None, (3_000, 4_000)))


def test_joins_prices_printed_one_per_line() -> None:
    first = "Chart\nAge Band 3 Lakhs 1 Crore\n0-17 \n8,525 \n \n10,859\n18-80 \n9,156\n"
    second = "Prospectus\n \n11,731\n>81\n20,000\n \n30,000\nZone B\n0-17\n1\n2"
    with pytest.raises(UnreadableDocumentError):  # a row cut by other text is not guessed
        read_price_table([first, second], "Chart")
    _, _, rows = read_price_table([first, second.replace("Prospectus\n", "")], "Chart")
    assert rows == (
        PriceRow(0, 17, (8_525, 10_859)),
        PriceRow(18, 80, (9_156, 11_731)),
        PriceRow(81, None, (20_000, 30_000)),
    )


TWO_PRODUCTS = "Chart\nAge 2 Lakhs 5 Lakhs 10 Lakhs 5 Lakhs 25 Lakhs\n0-17 1 2 3 9 9\n18+ 4 5 6 9 9"


def test_reads_only_the_columns_of_one_product() -> None:
    _, covers, rows = read_price_table([TWO_PRODUCTS], "Chart", columns=(2, 3))
    assert covers == (500_000, 1_000_000)
    assert rows == (PriceRow(0, 17, (2, 3)), PriceRow(18, None, (5, 6)))


@pytest.mark.parametrize("columns", [None, (2, 4), (4, 6)])
def test_refuses_columns_that_do_not_belong_together(columns: tuple[int, int] | None) -> None:
    with pytest.raises(UnreadableDocumentError):
        read_price_table([TWO_PRODUCTS], "Chart", columns=columns)


def test_a_row_must_fill_all_columns_even_when_only_some_are_read() -> None:
    text = TWO_PRODUCTS.replace("4 5 6 9 9", "4 5 6 9")
    with pytest.raises(UnreadableDocumentError, match="has 4 prices, not 5"):
        read_price_table([text], "Chart", columns=(2, 3))


DOWN_COLUMNS = (
    "ZONE B\n1A 1A\nInsured \nAge/SI\n3 Months to\n20 Years\n21-70 Years\nAbove 70 Years\n"
    "500000\n 4,423 \n 6,434 \n 20,000 \n7,50,000\n 5,000 \n 7,000 \n 30,000 \n",
    "1A+1C 1A+1C\nInsured \nAge/SI\n3 Months to\n20 Years\n500000\n 9 \n",
)


def test_reads_a_table_whose_text_runs_down_the_columns() -> None:
    page, covers, rows = read_price_columns(DOWN_COLUMNS, "ZONE B")
    assert (page, covers) == (1, (500_000, 750_000))
    assert rows == (
        PriceRow(0, 20, (4_423, 5_000)),
        PriceRow(21, 70, (6_434, 7_000)),
        PriceRow(71, None, (20_000, 30_000)),
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (" 7,000 \n", ""),  # one price is missing
        (" 7,000 \n", " 7,000 \n 7,100 \n"),  # one too many
        ("21-70", "22-70"),  # an age is skipped
        ("7,50,000\n 5,000 \n 7,000 \n 30,000 \n", ""),  # a single cover amount
        (" 7,000 \n", " 6,000 \n"),  # a higher cover costs less
        ("ZONE B", "ZONE C"),
    ],
)
def test_refuses_a_table_down_the_columns_it_cannot_trust(old: str, new: str) -> None:
    pages = [page.replace(old, new) for page in DOWN_COLUMNS]
    with pytest.raises(UnreadableDocumentError):
        read_price_columns(pages, "ZONE B")
