"""Letters lost by a PDF file are put back only when there is one sensible choice."""

from __future__ import annotations

import pytest

from app.domain.lost_letters import restore_lost_letters

WORDS = frozenset({"floater", "office", "suffer", "specified", "fixed"})


@pytest.mark.parametrize(
    ("broken", "mended"),
    [
        ("Family \ufffdoater, speci\ufffded.", "Family floater, specified."),
        ("O\ufffdce: su\ufffder", "Office: suffer"),
        ("un\ufffdnown \ufffd", "un\ufffdnown \ufffd"),  # not a known word
        ("no loss", "no loss"),
    ],
)
def test_restores_known_words(broken: str, mended: str) -> None:
    assert restore_lost_letters(broken, WORDS) == mended


def test_two_possible_words_are_left_alone() -> None:
    assert restore_lost_letters("\ufffdat", {"flat", "fiat"}) == "\ufffdat"
