"""Clause questions: a "yes" needs a quote that is in the clauses; two signals must agree."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.domain.enums import PromptName
from app.domain.ports import ParsedChunk, PolicyChunk
from app.services.clause_check import ClauseChecker
from app.services.document_text import chunks_within

LISTED = PolicyChunk("p", "00001", 2, "2.2", "Waiting period of 24 months for: Cataract surgery.")
OTHER = PolicyChunk("p", "00002", 3, "3", "We will not pay for: Hair transplant procedures.")


@dataclass
class Verdict:
    supported: bool
    quote: str | None

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        assert prompt is PromptName.VERIFY_FINDING
        return {"supported": self.supported, "evidence_quote": self.quote, "reason": "test"}

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        raise AssertionError


def _checker(supported: bool, quote: str | None) -> ClauseChecker:
    return ClauseChecker(Verdict(supported, quote), quote_threshold=90.0)


def test_supported_with_real_quote_names_the_clause() -> None:
    answer = _checker(True, "for: Cataract surgery").ask("statement", [OTHER, LISTED])
    assert answer.supported
    assert answer.source is not None
    assert (answer.source.page, answer.source.section) == (2, "2.2")


def test_yes_without_a_real_quote_is_not_evidence() -> None:
    assert not _checker(True, "for: Knee replacement").ask("statement", [LISTED]).supported
    assert not _checker(True, None).ask("statement", [LISTED]).supported


def test_claim_papers_state_it_only_with_a_real_quote() -> None:
    note = ParsedChunk("The patient fell from a ladder.", 1, None)
    assert _checker(True, "fell from a ladder").paper_stating("statement", [note]) is note
    assert _checker(True, "hit by a car").paper_stating("statement", [note]) is None
    assert _checker(True, "anything").paper_stating("statement", []) is None


def test_text_given_to_the_model_is_limited_to_whole_chunks() -> None:
    chunks = [ParsedChunk("x" * 40, page, None) for page in (1, 2, 3)]
    assert chunks_within(chunks, 90) == chunks[:2]


def test_no_clauses_means_no_call_and_no_support() -> None:
    assert not _checker(True, "anything").ask("statement", []).supported


def test_both_signals_yes() -> None:
    answer = _checker(True, "Cataract surgery").ask_named("s", "Cataract surgery", [LISTED])
    assert answer.applies is True
    assert answer.chunk == LISTED


def test_both_signals_no() -> None:
    answer = _checker(False, None).ask_named("s", "Appendix removal", [LISTED, OTHER])
    assert answer.applies is False
    assert answer.chunk is None


def test_model_no_but_name_present_is_open() -> None:
    answer = _checker(False, None).ask_named("s", "Cataract surgery", [OTHER, LISTED])
    assert answer.applies is None
    assert answer.chunk == LISTED  # the clause to show the user


def test_model_yes_but_name_absent_is_open() -> None:
    answer = _checker(True, "Cataract surgery").ask_named("s", "Knee replacement", [LISTED])
    assert answer.applies is None
    assert answer.chunk == LISTED
