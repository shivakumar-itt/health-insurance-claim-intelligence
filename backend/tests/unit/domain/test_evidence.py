from __future__ import annotations

import pytest

from app.domain.evidence import new_numbers, numbers_in, quote_in_text, value_in_quote

THRESHOLD = 90.0
TEXT = "The treatments listed below are payable only after 24 months of continuous cover."


class TestQuoteInText:
    def test_exact_substring(self) -> None:
        assert quote_in_text("payable only after 24 months", TEXT, THRESHOLD)

    def test_ignores_case_and_spacing(self) -> None:
        assert quote_in_text("PAYABLE  only\nafter 24 Months", TEXT, THRESHOLD)

    def test_allows_small_ocr_noise_in_words(self) -> None:
        assert quote_in_text("payahle only after 24 months", TEXT, THRESHOLD)

    def test_ocr_digit_in_a_word_counts_as_not_found(self) -> None:
        # Safe side: a stray digit could be a changed number, so the quote is rejected.
        assert not quote_in_text("payab1e only after 24 months", TEXT, THRESHOLD)

    @pytest.mark.parametrize(
        "quote", ["payable only after 36 months", "not covered at all", "", "   "]
    )
    def test_rejects_text_not_there(self, quote: str) -> None:
        assert not quote_in_text(quote, TEXT, THRESHOLD)

    def test_quote_longer_than_text(self) -> None:
        assert not quote_in_text(TEXT + " and more words", "24 months", THRESHOLD)


def test_value_in_quote() -> None:
    assert value_in_quote("24 months", "payable only after 24 months", THRESHOLD)
    assert not value_in_quote("36 months", "payable only after 24 months", THRESHOLD)


def test_numbers_are_canonical() -> None:
    assert numbers_in("INR 5,00,000 on 03/04/2025") == {"500000", "3", "4", "2025"}
    assert numbers_in("no numbers") == set()


def test_new_numbers() -> None:
    assert new_numbers("You waited 24 months.", ["required 24 months"]) == set()
    assert new_numbers("You waited 30 months.", ["required 24 months"]) == {"30"}
    assert new_numbers("On 3 April.", ["2025-04-03"]) == set()


def test_fuzzy_match_never_accepts_a_changed_number() -> None:
    # Regression: "36" vs "24" scored above the threshold before numbers were compared.
    assert not quote_in_text("payable only after 36 months", TEXT, THRESHOLD)
    assert not value_in_quote("Rs 3,000", "room rent up to Rs 2,000 per day", THRESHOLD)
