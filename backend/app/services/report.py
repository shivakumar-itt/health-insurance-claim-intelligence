"""The analysis report: what is stored with a case and returned by the API (camelCase JSON).

Built from domain objects only. Every finding carries its sources; user-facing wording of
reason codes is the frontend's job, so no text here is invented by the language model except
the explanations and the grievance draft, which passed the evidence checks.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from app.domain.analysis_config import GuidanceItem, RequiredDocument
from app.domain.entities import (
    ConsistencyResult,
    ExtractedField,
    FieldValue,
    Finding,
    PayableEstimate,
)
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    ConsistencyStatus,
    DocumentType,
    FieldName,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PolicyTermName,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
    RuleId,
    RuleStatus,
    SourceKind,
)
from app.domain.ports import ExplainedFinding
from app.domain.value_objects import Money, SourceRef
from app.services.letter_audit import AuditedStatement

DetailOut = str | int | float | bool | date | Decimal | None


class ReportModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, frozen=True, extra="forbid"
    )


class SourceOut(ReportModel):
    kind: SourceKind
    document_type: DocumentType
    page: int
    document_id: str | None = None
    section: str | None = None


class AppliedRuleOut(ReportModel):
    rule_id: RuleId
    status: RuleStatus


class FindingOut(ReportModel):
    finding_type: FindingType
    outcome: CheckOutcome
    reason: ReasonCode
    sources: list[SourceOut]
    rules_applied: list[AppliedRuleOut]
    deduction: Decimal | None
    requires_confirmation: bool
    details: dict[str, DetailOut]
    explanation: str | None


class FieldValueOut(ReportModel):
    field: FieldName
    value: str | None
    source: SourceOut


class ConsistencyOut(ReportModel):
    field: FieldName
    status: ConsistencyStatus
    reason: ReasonCode
    similarity: float | None
    values: list[FieldValueOut]


class ChecklistItemOut(ReportModel):
    code: str
    text: str
    document_type: DocumentType | None
    provided: bool | None  # None: not something uploaded to this tool


class GuidanceOut(ReportModel):
    code: str
    text: str


class PayableOut(ReportModel):
    claimed: Decimal
    deductions_total: Decimal
    payable: Decimal


class LetterStatementOut(ReportModel):
    text: str
    source: SourceOut
    basis: RejectionBasis
    cited_clause: str | None
    status: LetterAuditStatus
    clause_source: SourceOut | None


class AnalysisReport(ReportModel):
    case_id: uuid.UUID
    stage: CaseStage
    result: Likelihood | PostClaimResult
    rules_version: str
    config_version: str
    unverified_rules: list[RuleId]
    findings: list[FindingOut]
    consistency: list[ConsistencyOut]
    checklist: list[ChecklistItemOut]
    alerts: list[GuidanceOut]
    missing_evidence: list[GuidanceOut]
    next_steps: list[GuidanceOut]
    payable_estimate: PayableOut | None
    policy_terms_not_found: list[PolicyTermName]
    insurer_reason: str | None = None
    letter_audit: list[LetterStatementOut] = []
    grievance_draft: str | None = None


class ConsistencyReport(ReportModel):
    """Result of the standalone consistency check (nothing is stored)."""

    results: list[ConsistencyOut]
    findings: list[FindingOut]


# ---------------------------------------------------------------- builders


def source_out(source: SourceRef) -> SourceOut:
    return SourceOut(
        kind=source.kind,
        document_type=source.document_type,
        page=source.page,
        document_id=source.document_id,
        section=source.section,
    )


def finding_out(finding: Finding, explanation: str | None = None) -> FindingOut:
    return FindingOut(
        finding_type=finding.finding_type,
        outcome=finding.outcome,
        reason=finding.reason,
        sources=[source_out(source) for source in finding.sources],
        rules_applied=[
            AppliedRuleOut(rule_id=rule.rule_id, status=rule.status)
            for rule in finding.rules_applied
        ],
        deduction=None if finding.deduction is None else finding.deduction.amount,
        requires_confirmation=finding.requires_confirmation,
        details=dict(finding.details),
        explanation=explanation,
    )


def findings_out(items: Iterable[ExplainedFinding]) -> list[FindingOut]:
    return [finding_out(item.finding, item.explanation) for item in items]


def field_text(value: FieldValue | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, Money):
        return str(value.amount)
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def field_out(item: ExtractedField) -> FieldValueOut:
    return FieldValueOut(
        field=item.field, value=field_text(item.value), source=source_out(item.source)
    )


def consistency_out(results: Iterable[ConsistencyResult]) -> list[ConsistencyOut]:
    return [
        ConsistencyOut(
            field=result.field,
            status=result.status,
            reason=result.reason,
            similarity=None if result.similarity is None else round(result.similarity, 1),
            values=[field_out(item) for item in result.values],
        )
        for result in results
    ]


def checklist_out(
    required: Sequence[RequiredDocument], uploaded: Iterable[DocumentType]
) -> list[ChecklistItemOut]:
    present = set(uploaded)
    return [
        ChecklistItemOut(
            code=item.item.code,
            text=item.item.text,
            document_type=item.document_type,
            provided=None if item.document_type is None else item.document_type in present,
        )
        for item in required
    ]


def missing_documents(checklist: Iterable[ChecklistItemOut]) -> bool:
    return any(item.provided is False for item in checklist)


def guidance_out(items: Iterable[GuidanceItem]) -> list[GuidanceOut]:
    return [GuidanceOut(code=item.code, text=item.text) for item in items]


def payable_out(estimate: PayableEstimate | None) -> PayableOut | None:
    if estimate is None:
        return None
    return PayableOut(
        claimed=estimate.claimed.amount,
        deductions_total=estimate.deductions_total.amount,
        payable=estimate.payable.amount,
    )


def letter_audit_out(audited: Iterable[AuditedStatement]) -> list[LetterStatementOut]:
    return [
        LetterStatementOut(
            text=item.statement.text,
            source=source_out(item.statement.source),
            basis=item.statement.basis,
            cited_clause=item.statement.cited_clause,
            status=item.status,
            clause_source=None if item.clause is None else source_out(item.clause),
        )
        for item in audited
    ]


def unverified_rules(findings: Iterable[Finding]) -> list[RuleId]:
    """Rules used for this case that are not verified (shown with every result)."""
    used = {
        rule.rule_id: rule.status
        for finding in findings
        for rule in finding.rules_applied
        if rule.status is not RuleStatus.APPLIES_VERIFIED
        and rule.status is not RuleStatus.DOES_NOT_APPLY
    }
    return sorted(used)


def rules_applied_codes(findings: Iterable[Finding]) -> tuple[str, ...]:
    """``RULE_ID:STATUS`` for the audit log (identifiers only)."""
    return tuple(
        sorted(
            {
                f"{rule.rule_id.value}:{rule.status.value}"
                for finding in findings
                for rule in finding.rules_applied
            }
        )
    )


def report_json(report: BaseModel) -> Mapping[str, object]:
    return report.model_dump(mode="json", by_alias=True)
