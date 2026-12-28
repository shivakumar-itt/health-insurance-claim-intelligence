"""Pieces shared by the pre-claim, post-claim and consistency services."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, TypeVar

from app.domain.analysis_config import AnalysisConfig, GuidanceFacts, select_guidance
from app.domain.entities import (
    Case,
    CaseResult,
    ExtractedField,
    RuleEvaluation,
    RuleSet,
)
from app.domain.enums import CaseStage, FieldName, LetterAuditStatus, RejectionBasis
from app.domain.ports import ExplainedFinding
from app.domain.rules.cross_document import MatchingThresholds, check_consistency
from app.domain.rules.engine import RulesEngine
from app.domain.value_objects import Money, Sourced
from app.services.case_workflow import CaseWorkflow, PreparedCase, ReadDocument
from app.services.explainer import Explainer
from app.services.field_extraction import FieldExtractor, document_source_factory
from app.services.letter_audit import AuditedStatement
from app.services.policy_reader import PolicyReader, PolicyReading
from app.services.report import (
    AnalysisReport,
    checklist_out,
    consistency_out,
    findings_out,
    guidance_out,
    letter_audit_out,
    missing_documents,
    payable_out,
    report_json,
    rules_applied_codes,
    unverified_rules,
)

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class AnalysisToolkit:
    """Collaborators every analysis uses (built per request by the composition root)."""

    config: AnalysisConfig
    rules: RuleSet
    engine: RulesEngine
    thresholds: MatchingThresholds
    extractor: FieldExtractor
    policy_reader: PolicyReader
    explainer: Explainer

    def versions(self) -> dict[str, str]:
        return {"rules_version": self.rules.version, "config_version": self.config.version}


@dataclass(frozen=True, slots=True)
class DecidedCase:
    """A case after the rules engine: what was read, and what the code decided from it."""

    prepared: PreparedCase
    stage: CaseStage
    reading: PolicyReading
    fields: tuple[ExtractedField, ...]
    evaluation: RuleEvaluation
    result: CaseResult


@dataclass(frozen=True, slots=True)
class LetterResults:
    """What only a post-claim analysis adds to the report."""

    insurer_reason: str | None = None
    audited: tuple[AuditedStatement, ...] = ()
    grievance_draft: str | None = None


NO_LETTER: Final = LetterResults()


def read_claim_fields(
    extractor: FieldExtractor, config: AnalysisConfig, documents: Sequence[ReadDocument]
) -> tuple[ExtractedField, ...]:
    """The configured fields of each claim document, each sourced to its document and page."""
    fields: list[ExtractedField] = []
    for item in documents:
        doc_type = item.document.doc_type
        factory, default = document_source_factory(doc_type, item.document_id)
        fields.extend(
            extractor.extract_fields(
                doc_type, config.fields_by_document_type[doc_type], item.chunks, factory, default
            )
        )
    return tuple(fields)


def optional_money(value: Decimal | None) -> Money | None:
    return None if value is None else Money(value)


def agreed_value(
    fields: Sequence[ExtractedField], name: FieldName, kind: type[T]
) -> Sourced[T] | None:
    """The field's value if every document that states it gives the same value, else None."""
    present = [f for f in fields if f.field is name and isinstance(f.value, kind)]
    if not present or len({f.value for f in present}) != 1:
        return None
    value = present[0].value
    return Sourced(value, present[0].source) if isinstance(value, kind) else None


def complete_analysis(
    workflow: CaseWorkflow,
    kit: AnalysisToolkit,
    decided: DecidedCase,
    explained: Sequence[ExplainedFinding],
    letter: LetterResults = NO_LETTER,
) -> Case:
    """Build the report of a decided case and store it."""
    return workflow.complete(
        decided.prepared,
        result=decided.result,
        report=report_json(_build_report(kit, decided, explained, letter)),
        findings=explained,
        fields=decided.fields,
        rules_applied=rules_applied_codes(decided.evaluation.findings),
        versions=kit.versions(),
    )


def _build_report(
    kit: AnalysisToolkit,
    decided: DecidedCase,
    explained: Sequence[ExplainedFinding],
    letter: LetterResults,
) -> AnalysisReport:
    config, reading, findings = kit.config, decided.reading, decided.evaluation.findings
    checklist = checklist_out(
        config.required_documents[decided.stage],
        (item.document.doc_type for item in decided.prepared.documents),
    )
    facts = GuidanceFacts(
        stage=decided.stage,
        result=decided.result,
        findings=findings,
        missing_documents=missing_documents(checklist),
        unverified_bases=_unverified_bases(letter.audited),
    )
    return AnalysisReport(
        case_id=decided.prepared.case.id,
        stage=decided.stage,
        result=decided.result,
        rules_version=kit.rules.version,
        config_version=config.version,
        unverified_rules=unverified_rules(findings),
        findings=findings_out(explained),
        consistency=consistency_out(
            check_consistency(decided.fields, kit.thresholds, reading.facts.policy_period)
        ),
        checklist=checklist,
        alerts=guidance_out(select_guidance(config.alerts, facts)),
        missing_evidence=guidance_out(select_guidance(config.missing_evidence, facts)),
        next_steps=guidance_out(select_guidance(config.next_steps, facts)),
        payable_estimate=payable_out(decided.evaluation.payable_estimate),
        policy_terms_not_found=list(reading.terms_not_found),
        insurer_reason=letter.insurer_reason,
        letter_audit=letter_audit_out(letter.audited),
        grievance_draft=letter.grievance_draft,
    )


def _unverified_bases(audited: Sequence[AuditedStatement]) -> frozenset[RejectionBasis]:
    return frozenset(
        item.statement.basis for item in audited if item.status is LetterAuditStatus.CANNOT_VERIFY
    )
