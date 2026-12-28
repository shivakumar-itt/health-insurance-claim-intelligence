"""Builders for synthetic AnalysisReport objects used by the scoring tests."""

from __future__ import annotations

import uuid

from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    ConsistencyStatus,
    DocumentType,
    FieldName,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
    SourceKind,
)
from app.services.report import (
    AnalysisReport,
    ConsistencyOut,
    FieldValueOut,
    FindingOut,
    LetterStatementOut,
    SourceOut,
)

POLICY_PAGE = SourceOut(kind=SourceKind.POLICY, document_type=DocumentType.POLICY, page=3)
BILL_PAGE = SourceOut(
    kind=SourceKind.DOCUMENT, document_type=DocumentType.HOSPITAL_BILL, page=1, document_id="d1"
)


def finding(
    finding_type: FindingType,
    outcome: CheckOutcome,
    *,
    sourced: bool = True,
    kind: str | None = None,
) -> FindingOut:
    return FindingOut(
        finding_type=finding_type,
        outcome=outcome,
        reason=ReasonCode.WAITING_PERIOD_COMPLETE,
        sources=[POLICY_PAGE] if sourced else [],
        rules_applied=[],
        deduction=None,
        requires_confirmation=False,
        details={} if kind is None else {"kind": kind},
        explanation=None,
    )


def mismatch(
    field: FieldName, status: ConsistencyStatus = ConsistencyStatus.MISMATCH
) -> ConsistencyOut:
    return ConsistencyOut(
        field=field,
        status=status,
        reason=ReasonCode.VALUES_CONFLICT,
        similarity=None,
        values=[FieldValueOut(field=field, value="x", source=BILL_PAGE)],
    )


def statement(status: LetterAuditStatus) -> LetterStatementOut:
    return LetterStatementOut(
        text="The claim is rejected.",
        source=BILL_PAGE,
        basis=RejectionBasis.WAITING_PERIOD,
        cited_clause="3.2",
        status=status,
        clause_source=POLICY_PAGE,
    )


def report(result: Likelihood | PostClaimResult, **overrides: object) -> AnalysisReport:
    stage = CaseStage.PRE_CLAIM if isinstance(result, Likelihood) else CaseStage.POST_CLAIM
    values: dict[str, object] = {
        "case_id": uuid.uuid4(),
        "stage": stage,
        "result": result,
        "rules_version": "r1",
        "config_version": "c1",
        "unverified_rules": [],
        "findings": [],
        "consistency": [],
        "checklist": [],
        "alerts": [],
        "missing_evidence": [],
        "next_steps": [],
        "payable_estimate": None,
        "policy_terms_not_found": [],
        **overrides,
    }
    return AnalysisReport.model_validate(values)
