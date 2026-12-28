"""Pre-claim analysis end to end on fakes: code decides, every finding is sourced, the case and
audit trail are stored, and failures leave a FAILED case."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import ConflictError, InvalidInputError, UnreadableDocumentError
from app.domain.entities import SOURCE_REQUIRED_OUTCOMES
from app.domain.enums import (
    CaseStage,
    CaseStatus,
    CheckOutcome,
    DocumentType,
    FindingType,
    Likelihood,
    PromptName,
    ReasonCode,
    SourceKind,
)
from app.services.preclaim_service import PreClaimDetails
from app.services.report import AnalysisReport
from tests.unit.services.fakes import ScriptedAI, stored_case
from tests.unit.services.harness import (
    POLICY_VALUES,
    SPECIFIC_ILLNESS_CLAUSE,
    Harness,
    pdf,
    policy_pages,
    upload,
)

APPENDIX = PreClaimDetails(
    treatment="Appendix removal",
    planned_date=date(2024, 6, 15),
    estimated_cost=Decimal(100000),
    room_rent_per_day=Decimal(4000),
    stay_days=3,
    pre_existing_condition=False,
)
CATARACT = PreClaimDetails(
    treatment="Cataract surgery", planned_date=date(2024, 6, 15), pre_existing_condition=False
)


def _report(harness: Harness, case_id: uuid.UUID) -> AnalysisReport:
    case = stored_case(harness.repository, case_id)
    assert case.report is not None
    return AnalysisReport.model_validate(case.report)


def _by_type(report: AnalysisReport, finding_type: FindingType) -> list[CheckOutcome]:
    return [f.outcome for f in report.findings if f.finding_type is finding_type]


def test_likely_with_sourced_findings_and_deductions() -> None:
    harness = Harness()
    claim_form = harness.document(
        DocumentType.CLAIM_FORM, "Claim form. Patient: Test Person Alpha. Policy: SYN-A-0001."
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy(), claim_form), APPENDIX)

    assert case.status is CaseStatus.ANALYSED
    assert case.result is Likelihood.LIKELY
    report = _report(harness, case.id)
    assert report.result is Likelihood.LIKELY
    for finding in report.findings:
        if finding.outcome in SOURCE_REQUIRED_OUTCOMES:
            assert finding.sources, finding.reason
    assert _by_type(report, FindingType.POLICY_STATUS) == [CheckOutcome.SATISFIED]
    assert CheckOutcome.SATISFIED in _by_type(report, FindingType.WAITING_PERIOD)
    co_pay = next(f for f in report.findings if f.finding_type is FindingType.CO_PAYMENT)
    assert co_pay.deduction == Decimal("10000.00")
    assert co_pay.sources[0].kind is SourceKind.POLICY
    assert co_pay.sources[0].page == 3
    assert report.payable_estimate is not None
    assert report.payable_estimate.payable == Decimal("90000.00")
    assert any(item.code == "LIKELY_DEDUCTION" for item in report.alerts)


def test_checklist_marks_uploaded_documents() -> None:
    harness = Harness()
    claim_form = harness.document(
        DocumentType.CLAIM_FORM, "Claim form. Patient: Test Person Alpha."
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy(), claim_form), APPENDIX)
    checklist = {item.code: item.provided for item in _report(harness, case.id).checklist}
    assert checklist["CLAIM_FORM"] is True
    assert checklist["ID_PROOF"] is False
    assert checklist["DOCTOR_ADVICE"] is None  # not something this tool receives


def test_names_across_documents_are_compared() -> None:
    harness = Harness()
    harness.ai = ScriptedAI(
        values={**POLICY_VALUES, "PATIENT_NAME": ["Test Person Alpha", "Other Person Beta"]}
    )
    claim_form = harness.document(
        DocumentType.CLAIM_FORM, "Claim form. Patient: Other Person Beta."
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy(), claim_form), APPENDIX)
    report = _report(harness, case.id)
    names = next(item for item in report.consistency if item.field.value == "PATIENT_NAME")
    assert names.status.value == "MISMATCH"
    assert {value.source.kind for value in names.values} == {SourceKind.POLICY, SourceKind.DOCUMENT}
    assert case.result is Likelihood.UNCERTAIN  # a mismatch is an open point to fix


def test_unlikely_when_specific_illness_waiting_period_not_complete() -> None:
    harness = Harness()
    harness.ai = ScriptedAI(
        values=dict(POLICY_VALUES),
        answers={"specific illness waiting period to cataract": SPECIFIC_ILLNESS_CLAUSE},
    )
    policy = harness.policy(cover_since="01/04/2024")
    case = harness.preclaim().analyse(None, harness.uploads(policy), CATARACT)

    assert case.result is Likelihood.UNLIKELY
    report = _report(harness, case.id)
    blocking = [f for f in report.findings if f.outcome is CheckOutcome.BLOCKING]
    assert [f.reason for f in blocking] == [ReasonCode.WAITING_PERIOD_NOT_COMPLETE]
    assert blocking[0].sources[0].page == 2
    assert blocking[0].explanation == "This clause applies to your case."
    assert any(item.code == "WAITING_PERIOD_NOT_COMPLETE" for item in report.alerts)
    assert any(item.code == "ASK_HOW_CLAUSE_APPLIES" for item in report.next_steps)


LISTED = {"specific illness waiting period to cataract": SPECIFIC_ILLNESS_CLAUSE}


def test_treatment_named_in_a_waiting_period_list_is_not_taken_as_excluded() -> None:
    harness = Harness(ai=ScriptedAI(values=dict(POLICY_VALUES), answers=LISTED))
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), CATARACT)
    report = _report(harness, case.id)
    assert CheckOutcome.OPEN_CONDITION not in _by_type(report, FindingType.EXCLUSION)
    assert case.result is Likelihood.LIKELY


@pytest.mark.parametrize(
    ("clause", "outcome"),
    [
        ("Sub-limit: Cataract surgery is payable up to INR 40,000.", None),
        ("Exclusions: we will not pay for Cataract surgery.", CheckOutcome.BLOCKING),
    ],
)
def test_only_a_clause_that_excludes_the_treatment_is_an_exclusion(
    clause: str, outcome: CheckOutcome | None
) -> None:
    harness = Harness(
        ai=ScriptedAI(
            values={**POLICY_VALUES, "SUB_LIMIT": ["INR 40,000"]},
            answers={**LISTED, "excludes cataract": "we will not pay for Cataract surgery"},
        )
    )
    pages = policy_pages()
    data = harness.parser.register(pdf("own clause"), *pages, clause)
    case = harness.preclaim().analyse(None, harness.uploads(upload(data)), CATARACT)
    found = _by_type(_report(harness, case.id), FindingType.EXCLUSION)
    assert (outcome in found) if outcome else (CheckOutcome.OPEN_CONDITION not in found)


def test_sub_limit_in_the_waiting_period_clause_does_not_hide_the_waiting_period() -> None:
    harness = Harness(
        ai=ScriptedAI(values={**POLICY_VALUES, "SUB_LIMIT": ["INR 40,000"]}, answers=LISTED)
    )
    first, second, third = policy_pages(cover_since="01/04/2024")
    both = f"{SPECIFIC_ILLNESS_CLAUSE} Sub-limit for Cataract surgery: INR 40,000."
    data = harness.parser.register(
        pdf("one clause"), first, second.replace(SPECIFIC_ILLNESS_CLAUSE, both), third
    )
    case = harness.preclaim().analyse(None, harness.uploads(upload(data)), CATARACT)
    assert case.result is Likelihood.UNLIKELY


def test_model_saying_listed_without_naming_the_treatment_stays_open() -> None:
    harness = Harness()
    harness.ai = ScriptedAI(
        values=dict(POLICY_VALUES),
        # The quote is real, but the clause does not name this treatment.
        answers={"specific illness waiting period to knee": SPECIFIC_ILLNESS_CLAUSE},
    )
    details = PreClaimDetails(
        treatment="Knee replacement", planned_date=date(2024, 6, 15), pre_existing_condition=False
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), details)
    report = _report(harness, case.id)
    assert ReasonCode.WAITING_PERIOD_APPLICABILITY_UNKNOWN in {f.reason for f in report.findings}
    assert case.result is Likelihood.CANNOT_ESTIMATE


def test_missing_planned_date_cannot_estimate() -> None:
    harness = Harness()
    details = PreClaimDetails(treatment="Appendix removal", pre_existing_condition=False)
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), details)
    report = _report(harness, case.id)
    assert case.result is Likelihood.CANNOT_ESTIMATE
    assert any(item.code == "TREATMENT_DATE_PROOF" for item in report.missing_evidence)
    assert any(item.code == "ADD_MISSING_DETAILS" for item in report.next_steps)


def test_rejected_explanation_is_dropped_not_shown() -> None:
    harness = Harness()
    harness.ai = ScriptedAI(
        values=dict(POLICY_VALUES),
        explain=lambda v: {
            "explanation": "You must wait 99 months.",  # a number in neither finding nor clause
            "clause_quote": v["clause_text"].split(".")[0],
        },
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    report = _report(harness, case.id)
    assert all(finding.explanation is None for finding in report.findings)


@pytest.mark.parametrize(
    "promise",
    ["The wait is over, so the claim can be paid.", "The rules engine found the wait complete."],
)
def test_explanation_that_says_what_happens_to_the_claim_is_not_shown(promise: str) -> None:
    harness = Harness()
    harness.ai = ScriptedAI(
        values=dict(POLICY_VALUES),
        explain=lambda v: {
            "explanation": promise,
            "clause_quote": v["clause_text"].split(".")[0],
        },
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    report = _report(harness, case.id)
    assert all(finding.explanation is None for finding in report.findings)


def test_audit_trail_and_stored_records() -> None:
    harness = Harness()
    claim_form = harness.document(
        DocumentType.CLAIM_FORM, "Claim form. Patient: Test Person Alpha."
    )
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy(), claim_form), APPENDIX)
    assert harness.repository.actions(case.id) == [
        "CASE_CREATED",
        "POLICY_INDEXED",
        "ANALYSIS_COMPLETED",
    ]
    completed = harness.repository.audit[-1]
    assert completed.result == "LIKELY"
    assert completed.inputs is not None
    assert completed.inputs["documents"] == {"CLAIM_FORM": 1}
    assert harness.repository.findings[case.id]
    stored = stored_case(harness.repository, case.id)
    assert [d.doc_type for d in stored.documents] == [DocumentType.POLICY, DocumentType.CLAIM_FORM]
    assert stored.policy_id is not None
    assert stored.treatment == "Appendix removal"


def test_policy_is_indexed_once_and_reused() -> None:
    harness = Harness()
    first = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    second = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    assert harness.repository.actions(second.id)[1] == "POLICY_REUSED"
    assert first.policy_id == second.policy_id
    assert harness.parser.parsed == 1


def test_retrieval_is_scoped_to_the_case_policy() -> None:
    harness = Harness()
    other = harness.parser.register(b"%PDF-1.4 other policy", "Other policy text.")
    harness.indexing().ingest(other, "other.pdf")
    case = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    assert set(harness.store.searches) == {case.policy_id}


def test_reuse_stored_policy_by_id() -> None:
    harness = Harness()
    first = harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    assert first.policy_id is not None
    uploads = harness.uploads(harness.policy())
    by_id = type(uploads)(policy=None, policy_id=first.policy_id, documents=())
    second = harness.preclaim().analyse(None, by_id, APPENDIX)
    assert second.result is first.result


def test_attaches_to_created_case_once() -> None:
    harness = Harness()
    created = harness.cases().create(CaseStage.PRE_CLAIM)
    analysed = harness.preclaim().analyse(created.id, harness.uploads(harness.policy()), APPENDIX)
    assert analysed.id == created.id
    with pytest.raises(ConflictError):
        harness.preclaim().analyse(created.id, harness.uploads(harness.policy()), APPENDIX)


def test_post_claim_case_cannot_be_used_for_pre_claim() -> None:
    harness = Harness()
    created = harness.cases().create(CaseStage.POST_CLAIM)
    with pytest.raises(ConflictError):
        harness.preclaim().analyse(created.id, harness.uploads(harness.policy()), APPENDIX)


def test_policy_and_policy_id_are_exclusive() -> None:
    harness = Harness()
    uploads = harness.uploads(harness.policy())
    both = type(uploads)(policy=uploads.policy, policy_id="a" * 64, documents=())
    with pytest.raises(InvalidInputError):
        harness.preclaim().analyse(None, both, APPENDIX)
    assert not harness.repository.cases  # rejected before any case was created


def test_failure_marks_case_failed_and_reraises() -> None:
    harness = Harness()
    unreadable = harness.document(DocumentType.CLAIM_FORM)  # no pages: no text
    with pytest.raises(UnreadableDocumentError):
        harness.preclaim().analyse(None, harness.uploads(harness.policy(), unreadable), APPENDIX)
    (case,) = harness.repository.cases.values()
    assert case.status is CaseStatus.FAILED
    assert harness.repository.actions(case.id)[-1] == "ANALYSIS_FAILED"
    assert harness.repository.audit[-1].inputs == {"error": "UNREADABLE_DOCUMENT"}


def test_model_is_only_asked_for_known_prompts() -> None:
    harness = Harness()
    harness.preclaim().analyse(None, harness.uploads(harness.policy()), APPENDIX)
    assert set(harness.ai.prompts()) <= {
        PromptName.EXTRACT_FIELDS,
        PromptName.VERIFY_FINDING,
        PromptName.EXPLAIN_CLAUSE,
    }
