"""Business content for an analysis, loaded from ``config/analysis.yaml`` (never written in code).

- which fields to read from each document type, and which policy terms from which clauses;
- the retrieval query for each policy topic and the statement behind each policy question;
- the documents each flow needs;
- alerts, missing-evidence items and next steps, each a ``GuidanceRule`` whose conditions are
  evaluated here by one generic function.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from app.domain.entities import CaseResult, Finding
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    DocumentType,
    FieldName,
    PolicyQuestion,
    PolicyTermName,
    ReasonCode,
    RejectionBasis,
    RetrievalTopic,
)

TREATMENT_PLACEHOLDER = "{treatment}"
STATEMENT_PLACEHOLDER = "{statement}"


@dataclass(frozen=True, slots=True)
class GuidanceItem:
    """A code (stable, for the frontend and tests) and the text shown to the user."""

    code: str
    text: str


@dataclass(frozen=True, slots=True)
class GuidanceCondition:
    """Every condition that is set must hold. With none set, the rule always applies."""

    results: frozenset[CaseResult] = frozenset()
    reasons: frozenset[ReasonCode] = frozenset()
    outcomes: frozenset[CheckOutcome] = frozenset()  # narrows ``reasons`` to these outcomes
    has_deduction: bool | None = None
    missing_documents: bool | None = None
    unverified_bases: frozenset[RejectionBasis] = frozenset()


@dataclass(frozen=True, slots=True)
class GuidanceRule:
    item: GuidanceItem
    stages: frozenset[CaseStage]
    when: GuidanceCondition = field(default_factory=GuidanceCondition)


@dataclass(frozen=True, slots=True)
class GuidanceFacts:
    """What guidance rules may look at."""

    stage: CaseStage
    result: CaseResult
    findings: tuple[Finding, ...]
    missing_documents: bool
    unverified_bases: frozenset[RejectionBasis] = frozenset()


@dataclass(frozen=True, slots=True)
class RequiredDocument:
    item: GuidanceItem
    document_type: DocumentType | None  # None: not uploaded to this tool (e.g. doctor's advice)


@dataclass(frozen=True, slots=True)
class PolicyQuestionConfig:
    topic: RetrievalTopic | None  # None: the clause comes from elsewhere (e.g. a cited clause)
    statement: str  # may contain {treatment} / {statement}


@dataclass(frozen=True, slots=True)
class AnalysisConfig:
    version: str
    fields_by_document_type: Mapping[DocumentType, tuple[FieldName, ...]]
    schedule_fields: tuple[FieldName, ...]
    schedule_terms: tuple[PolicyTermName, ...]
    schedule_max_pages: int
    retrieval_queries: Mapping[RetrievalTopic, str]
    terms_by_topic: Mapping[RetrievalTopic, tuple[PolicyTermName, ...]]
    # Terms counted only if the clause they are read from names the treatment (e.g. a sub-limit).
    terms_naming_treatment: frozenset[PolicyTermName]
    accident_papers: tuple[DocumentType, ...]  # papers that can tell of an accident, in order
    questions: Mapping[PolicyQuestion, PolicyQuestionConfig]
    required_documents: Mapping[CaseStage, tuple[RequiredDocument, ...]]
    alerts: tuple[GuidanceRule, ...]
    missing_evidence: tuple[GuidanceRule, ...]
    next_steps: tuple[GuidanceRule, ...]
    explanations_never_say: tuple[str, ...]


def _has_reason(condition: GuidanceCondition, findings: Iterable[Finding]) -> bool:
    return any(
        finding.reason in condition.reasons
        and (not condition.outcomes or finding.outcome in condition.outcomes)
        for finding in findings
    )


def condition_holds(condition: GuidanceCondition, facts: GuidanceFacts) -> bool:
    checks: list[bool] = []
    if condition.results:
        checks.append(facts.result in condition.results)
    if condition.reasons:
        checks.append(_has_reason(condition, facts.findings))
    if condition.has_deduction is not None:
        deducted = any(
            f.deduction is not None and not f.deduction.is_zero() for f in facts.findings
        )
        checks.append(deducted is condition.has_deduction)
    if condition.missing_documents is not None:
        checks.append(facts.missing_documents is condition.missing_documents)
    if condition.unverified_bases:
        checks.append(bool(condition.unverified_bases & facts.unverified_bases))
    return all(checks)


def select_guidance(
    rules: Iterable[GuidanceRule], facts: GuidanceFacts
) -> tuple[GuidanceItem, ...]:
    """Items of the rules that apply, in config order, without duplicates."""
    selected = (
        rule.item
        for rule in rules
        if facts.stage in rule.stages and condition_holds(rule.when, facts)
    )
    return tuple(dict.fromkeys(selected))
