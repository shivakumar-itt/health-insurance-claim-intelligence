"""Post-claim analysis on fakes: letter audit from the rules engine's findings, clause location,
result, and a grievance draft only when there are grounds."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from app.core.errors import InvalidInputError
from app.domain.entities import Case
from app.domain.enums import (
    DocumentType,
    LetterAuditStatus,
    PostClaimResult,
    PromptName,
    ReasonCode,
    RejectionBasis,
    SourceKind,
)
from app.services.postclaim_service import PostClaimDetails
from app.services.report import AnalysisReport
from tests.unit.services.fakes import ScriptedAI, stored_case
from tests.unit.services.harness import POLICY_VALUES, SPECIFIC_ILLNESS_CLAUSE, Harness

STATEMENT = "The specific illness waiting period of 24 months was not complete."
LETTER_PAGE = f"Claim decision. Patient: Test Person Alpha. Your claim is rejected. {STATEMENT}"
LETTER_OUTPUT = {
    "insurer_reason": "The insurer says a waiting period was not complete.",
    "statements": [
        {"text": STATEMENT, "page": 1, "basis": "WAITING_PERIOD", "cited_clause": "Section 2"},
        {"text": "This sentence is not in the letter.", "page": 1, "basis": "EXCLUSION"},
    ],
}
NO_PED = PostClaimDetails(pre_existing_condition=False)


ANSWERS = {
    "specific illness waiting period to cataract": SPECIFIC_ILLNESS_CLAUSE,
    "policy rule that the insurer refers to": SPECIFIC_ILLNESS_CLAUSE,
}

INITIAL_WAITING_CLAUSE = "claims in the first 30 days are not payable"
ACCIDENT_NOTE = "The patient fell from a ladder on 14/06/2024."
ACCIDENT_QUESTION = "treatment in this claim was needed because of an accident"
# The insurer rejects for the initial waiting period, which the policy lifts for accidents.
INITIAL_WAITING_ANSWERS = {
    "policy rule that the insurer refers to": INITIAL_WAITING_CLAUSE,
    ACCIDENT_QUESTION: ACCIDENT_NOTE,
    "initial waiting period does not apply": "except claims arising from an accident",
}


def _ai(
    answers: Mapping[str, str | None] | None = None, grievance: str | None = None
) -> ScriptedAI:
    values = {
        **POLICY_VALUES,
        "TREATMENT": ["Cataract surgery"],
        "ADMISSION_DATE": ["15/06/2024"],
        "TOTAL_AMOUNT": ["INR 60,000"],
    }
    ai = ScriptedAI(values=values, answers=ANSWERS if answers is None else answers)
    ai.letter = LETTER_OUTPUT
    if grievance is not None:
        ai.grievance = grievance
    return ai


def _run(
    harness: Harness, details: PostClaimDetails = NO_PED, cover_since: str = "01/04/2021"
) -> tuple[Case, AnalysisReport]:
    letter = harness.document(DocumentType.REJECTION_LETTER, LETTER_PAGE)
    summary = harness.document(
        DocumentType.DISCHARGE_SUMMARY,
        "Discharge summary. Treatment: Cataract surgery. Admitted 15/06/2024.",
    )
    bill = harness.document(DocumentType.HOSPITAL_BILL, "Final bill. Total: INR 60,000.")
    policy = harness.policy(cover_since=cover_since)
    case = harness.postclaim().analyse(
        None, harness.uploads(policy, letter, summary, bill), details
    )
    stored = stored_case(harness.repository, case.id)
    assert stored.report is not None
    return case, AnalysisReport.model_validate(stored.report)


def test_contradicted_statement_gives_grounds_and_a_draft() -> None:
    harness = Harness(ai=_ai())
    case, report = _run(harness)

    assert case.result is PostClaimResult.GROUNDS_TO_CHALLENGE
    (statement,) = report.letter_audit  # the invented statement was dropped
    assert statement.basis is RejectionBasis.WAITING_PERIOD
    assert statement.status is LetterAuditStatus.CONTRADICTED
    assert statement.source.document_type is DocumentType.REJECTION_LETTER
    assert statement.clause_source is not None
    assert statement.clause_source.kind is SourceKind.POLICY
    assert statement.clause_source.page == 2
    assert report.grievance_draft is not None
    assert report.insurer_reason == LETTER_OUTPUT["insurer_reason"]
    assert report.payable_estimate is not None
    assert report.payable_estimate.claimed == Decimal("60000.00")
    grounds = next(v for p, v in harness.ai.calls if p is PromptName.DRAFT_GRIEVANCE)["grounds"]
    assert STATEMENT in grounds
    assert "policy page 2" in grounds
    assert {item.code for item in report.next_steps} >= {"RAISE_WRITTEN_GRIEVANCE"}


def test_supported_statement_appears_justified_without_draft() -> None:
    harness = Harness(ai=_ai())
    case, report = _run(harness, cover_since="01/04/2024")
    assert case.result is PostClaimResult.APPEARS_JUSTIFIED
    assert report.letter_audit[0].status is LetterAuditStatus.SUPPORTED
    assert report.grievance_draft is None
    assert PromptName.DRAFT_GRIEVANCE not in harness.ai.prompts()


def test_unknown_pre_existing_condition_cannot_assess() -> None:
    harness = Harness(ai=_ai())
    case, report = _run(harness, details=PostClaimDetails())
    assert case.result is PostClaimResult.CANNOT_ASSESS
    assert report.letter_audit[0].status is LetterAuditStatus.CANNOT_VERIFY
    assert any(item.code == "CONTINUOUS_COVER_PROOF" for item in report.missing_evidence)
    assert report.grievance_draft is None


def test_clause_not_located_cannot_assess() -> None:
    harness = Harness(
        ai=_ai(answers={"specific illness waiting period to cataract": SPECIFIC_ILLNESS_CLAUSE})
    )
    case, report = _run(harness)
    assert report.letter_audit[0].clause_source is None
    assert case.result is PostClaimResult.CANNOT_ASSESS


def test_draft_with_an_invented_number_is_discarded() -> None:
    harness = Harness(ai=_ai(grievance="I waited 99 months; please review."))
    case, report = _run(harness)
    assert case.result is PostClaimResult.GROUNDS_TO_CHALLENGE
    assert report.grievance_draft is None


def test_treatment_comes_from_the_papers_when_not_entered() -> None:
    harness = Harness(ai=_ai())
    _run(harness)
    statements = [v["statement"] for p, v in harness.ai.calls if p is PromptName.VERIFY_FINDING]
    assert any("Cataract surgery" in statement for statement in statements)


def _run_fracture(harness: Harness, note: str) -> tuple[PostClaimResult, AnalysisReport]:
    """A claim in the first 30 days of cover, rejected for the initial waiting period."""
    case = harness.postclaim().analyse(
        None,
        harness.uploads(
            harness.policy(cover_since="01/06/2024"),
            harness.document(DocumentType.REJECTION_LETTER, LETTER_PAGE),
            harness.document(
                DocumentType.DISCHARGE_SUMMARY,
                f"Discharge summary. Treatment: Wrist fracture. Admitted 15/06/2024. {note}",
            ),
        ),
        NO_PED,
    )
    assert isinstance(case.result, PostClaimResult)
    report = stored_case(harness.repository, case.id).report
    return case.result, AnalysisReport.model_validate(report)


def _fracture_ai(answers: Mapping[str, str | None] = INITIAL_WAITING_ANSWERS) -> ScriptedAI:
    ai = _ai(answers=answers)
    ai.values = {
        **ai.values,
        "TREATMENT": ["Wrist fracture"],
        "CONTINUOUS_COVER_SINCE": ["01/06/2024"],
    }
    return ai


def test_initial_waiting_period_blocks_a_claim_that_was_no_accident() -> None:
    result, _ = _run_fracture(Harness(ai=_fracture_ai()), note="")
    assert result is PostClaimResult.APPEARS_JUSTIFIED


def test_accident_that_the_policy_exempts_gives_grounds_with_both_sources() -> None:
    harness = Harness(ai=_fracture_ai())
    result, report = _run_fracture(harness, note=ACCIDENT_NOTE)
    assert result is PostClaimResult.GROUNDS_TO_CHALLENGE
    assert report.letter_audit[0].status is LetterAuditStatus.CONTRADICTED
    lifted = next(
        f for f in report.findings if f.reason is ReasonCode.WAITING_PERIOD_LIFTED_FOR_ACCIDENT
    )
    assert {source.document_type for source in lifted.sources} == {
        DocumentType.POLICY,
        DocumentType.DISCHARGE_SUMMARY,
    }
    grounds = next(v for p, v in harness.ai.calls if p is PromptName.DRAFT_GRIEVANCE)["grounds"]
    assert "discharge summary page 1" in grounds
    assert report.grievance_draft is not None


def test_accident_without_a_clause_that_exempts_it_cannot_be_assessed() -> None:
    answers = {**INITIAL_WAITING_ANSWERS, "initial waiting period does not apply": None}
    result, report = _run_fracture(Harness(ai=_fracture_ai(answers)), note=ACCIDENT_NOTE)
    assert result is PostClaimResult.CANNOT_ASSESS
    assert report.grievance_draft is None


@pytest.mark.parametrize(
    ("exemption", "expected"),
    [
        (SPECIFIC_ILLNESS_CLAUSE, PostClaimResult.GROUNDS_TO_CHALLENGE),
        (None, PostClaimResult.APPEARS_JUSTIFIED),
    ],
)
def test_listed_illness_keeps_its_wait_unless_the_policy_exempts_accidents(
    exemption: str | None, expected: PostClaimResult
) -> None:
    answers = {
        **ANSWERS,
        ACCIDENT_QUESTION: "Treatment: Cataract surgery",
        "specific illness waiting period does not apply": exemption,
        "initial waiting period does not apply": "except claims arising from an accident",
    }
    case, _ = _run(Harness(ai=_ai(answers=answers)), cover_since="01/04/2024")
    assert case.result is expected


def test_accident_is_asked_only_when_a_waiting_period_is_the_reason() -> None:
    harness = Harness(ai=_ai())
    harness.ai.letter = {
        **LETTER_OUTPUT,
        "statements": [{"text": STATEMENT, "page": 1, "basis": "EXCLUSION"}],
    }
    _run(harness)
    asked = [v["statement"] for p, v in harness.ai.calls if p is PromptName.VERIFY_FINDING]
    assert not any(ACCIDENT_QUESTION in statement for statement in asked)


@pytest.mark.parametrize("letters", [0, 2])
def test_exactly_one_rejection_letter(letters: int) -> None:
    harness = Harness(ai=_ai())
    documents = [
        harness.document(DocumentType.REJECTION_LETTER, LETTER_PAGE) for _ in range(letters)
    ]
    with pytest.raises(InvalidInputError):
        harness.postclaim().analyse(None, harness.uploads(harness.policy(), *documents), NO_PED)
    assert not harness.repository.cases
