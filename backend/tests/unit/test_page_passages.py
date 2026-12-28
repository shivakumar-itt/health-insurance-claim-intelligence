from __future__ import annotations

import pytest

from app.core.errors import UnreadableDocumentError
from app.infrastructure.parsing import page_passages
from app.infrastructure.parsing.page_passages import PagePassageParser, split_passages


def words(text: str) -> int:
    return len(text.split())


class Pages:
    def __init__(self, *pages: str) -> None:
        self._pages = pages

    def pages(self, data: bytes) -> tuple[str, ...]:
        del data
        return self._pages


class WordTokenizer:
    def count_tokens(self, text: str) -> int:
        return words(text)


def parser(monkeypatch: pytest.MonkeyPatch, *pages: str) -> PagePassageParser:
    monkeypatch.setattr(page_passages, "load_tokenizer", lambda *_: WordTokenizer())
    return PagePassageParser(Pages(*pages), "any-model", 5)


def test_passages_keep_whole_lines_and_leave_out_empty_ones() -> None:
    text = "Maternity is covered\n\n  after 24 months \nCo-payment is 20%"
    assert list(split_passages(text, 6, words)) == [
        "Maternity is covered\nafter 24 months",
        "Co-payment is 20%",
    ]


def test_a_line_that_is_too_long_is_cut_between_words_and_loses_nothing() -> None:
    parts = list(split_passages("one two three four five six seven", 3, words))
    assert parts == ["one two three", "four five six", "seven"]


def test_a_single_word_over_the_limit_is_kept() -> None:
    assert list(split_passages("word", 0, words)) == ["word"]


def test_each_passage_has_its_own_page(monkeypatch: pytest.MonkeyPatch) -> None:
    parsed = parser(monkeypatch, "Cover starts\nat once", "", "Not covered").parse(b"", "x.pdf")
    assert parsed.page_count == 3
    assert [(c.page, c.text, c.section) for c in parsed.chunks] == [
        (1, "Cover starts\nat once", None),
        (3, "Not covered", None),
    ]


def test_a_document_without_text_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnreadableDocumentError):
        parser(monkeypatch, " ", "").parse(b"", "x.pdf")
