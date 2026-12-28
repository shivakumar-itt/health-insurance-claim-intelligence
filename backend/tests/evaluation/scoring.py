"""Scoring: compare each case's report with its hand labels, and sum up against the targets.

Pure functions only (no I/O), so the scoring itself is unit-tested. The targets are the success
metrics of the project document (section 21); they are goals, not results.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final

from app.domain.enums import CaseStage, CheckOutcome, ConsistencyStatus, FieldName
from app.services.report import AnalysisReport, FindingOut
from tests.evaluation.case_set import EvaluationCase, ExpectedFinding

# Success metrics, project document section 21.
RESULT_MATCH_TARGET: Final = 0.9
PLANTED_FOUND_TARGET: Final = 0.9
BLOCKING_RATED_LIKELY_TARGET: Final = 0
UNSOURCED_FINDINGS_TARGET: Final = 0

# A finding without a source is acceptable only when it is marked as not assessed.
OUTCOMES_ALLOWED_WITHOUT_SOURCE: Final = frozenset(
    {CheckOutcome.NOT_ASSESSABLE, CheckOutcome.MISSING_INFORMATION, CheckOutcome.NOT_APPLICABLE}
)
KIND_DETAIL: Final = "kind"


@dataclass(frozen=True, slots=True)
class SystemOutcome:
    """What one run produced for a case: a report, or the error code that stopped it."""

    case_id: str
    report: AnalysisReport | None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class SourceCounts:
    total: int = 0
    sourced: int = 0
    marked_not_assessed: int = 0
    unsourced: int = 0


@dataclass(frozen=True, slots=True)
class CaseScore:
    case_id: str
    stage: CaseStage
    expected: str
    actual: str | None
    error: str | None
    result_match: bool
    findings_expected: int
    findings_matched: int
    missing_findings: tuple[str, ...]
    planted: tuple[FieldName, ...]
    planted_found: tuple[FieldName, ...]
    false_alarms: tuple[FieldName, ...]
    blocking_rated_likely: bool
    sources: SourceCounts
    letter_audit_match: bool | None


@dataclass(frozen=True, slots=True)
class Rate:
    hits: int
    total: int

    @property
    def value(self) -> float | None:
        return None if self.total == 0 else self.hits / self.total


@dataclass(frozen=True, slots=True)
class Summary:
    cases: int
    errors: int
    result_match: Rate
    result_match_pre: Rate
    result_match_post: Rate
    findings_match: Rate
    planted_found: Rate
    false_alarms: int
    blocking_rated_likely: int
    sources: SourceCounts
    letter_audit_match: Rate
    targets_met: dict[str, bool] = field(default_factory=dict)


# ---------------------------------------------------------------- per case


def finding_matches(expected: ExpectedFinding, finding: FindingOut) -> bool:
    if finding.finding_type is not expected.type or finding.outcome is not expected.outcome:
        return False
    return expected.kind is None or finding.details.get(KIND_DETAIL) == expected.kind.value


def _describe(expected: ExpectedFinding) -> str:
    kind = "" if expected.kind is None else f"/{expected.kind.value}"
    return f"{expected.type.value}{kind}:{expected.outcome.value}"


def flagged_fields(report: AnalysisReport) -> frozenset[FieldName]:
    """Fields the system reports as disagreeing across the papers (or with the policy)."""
    return frozenset(r.field for r in report.consistency if r.status is ConsistencyStatus.MISMATCH)


def source_counts(findings: Iterable[FindingOut]) -> SourceCounts:
    total = sourced = marked = unsourced = 0
    for finding in findings:
        total += 1
        if finding.sources:
            sourced += 1
        elif finding.outcome in OUTCOMES_ALLOWED_WITHOUT_SOURCE:
            marked += 1
        else:
            unsourced += 1
    return SourceCounts(total, sourced, marked, unsourced)


def _letter_audit_match(case: EvaluationCase, report: AnalysisReport) -> bool | None:
    if case.stage is not CaseStage.POST_CLAIM:
        return None
    statuses = {item.status for item in report.letter_audit}
    return set(case.labels.letter_audit) <= statuses


def score_case(case: EvaluationCase, outcome: SystemOutcome) -> CaseScore:
    labels, report = case.labels, outcome.report
    planted = tuple(labels.planted_errors)
    if report is None:
        return CaseScore(
            case_id=case.id,
            stage=case.stage,
            expected=labels.result.value,
            actual=None,
            error=outcome.error,
            result_match=False,
            findings_expected=len(labels.findings),
            findings_matched=0,
            missing_findings=tuple(_describe(e) for e in labels.findings),
            planted=planted,
            planted_found=(),
            false_alarms=(),
            blocking_rated_likely=False,
            sources=SourceCounts(),
            letter_audit_match=None if case.stage is CaseStage.PRE_CLAIM else False,
        )
    missing = tuple(
        _describe(e)
        for e in labels.findings
        if not any(finding_matches(e, f) for f in report.findings)
    )
    flagged = flagged_fields(report)
    actual = report.result.value
    return CaseScore(
        case_id=case.id,
        stage=case.stage,
        expected=labels.result.value,
        actual=actual,
        error=outcome.error,
        result_match=actual == labels.result.value,
        findings_expected=len(labels.findings),
        findings_matched=len(labels.findings) - len(missing),
        missing_findings=missing,
        planted=planted,
        planted_found=tuple(name for name in planted if name in flagged),
        false_alarms=tuple(sorted(flagged - set(planted))),
        blocking_rated_likely=labels.blocking and actual == "LIKELY",
        sources=source_counts(report.findings),
        letter_audit_match=_letter_audit_match(case, report),
    )


# ---------------------------------------------------------------- summary


def _rate(flags: Iterable[bool]) -> Rate:
    values = list(flags)
    return Rate(sum(values), len(values))


def _add(counts: Iterable[SourceCounts]) -> SourceCounts:
    items = list(counts)
    return SourceCounts(
        total=sum(c.total for c in items),
        sourced=sum(c.sourced for c in items),
        marked_not_assessed=sum(c.marked_not_assessed for c in items),
        unsourced=sum(c.unsourced for c in items),
    )


def _meets(rate: Rate, target: float) -> bool:
    value = rate.value
    return value is not None and value >= target


def summarise(scores: Sequence[CaseScore]) -> Summary:
    planted_total = sum(len(s.planted) for s in scores)
    planted_found = sum(len(s.planted_found) for s in scores)
    blocking = sum(s.blocking_rated_likely for s in scores)
    sources = _add(s.sources for s in scores)
    result_match = _rate(s.result_match for s in scores)
    planted = Rate(planted_found, planted_total)
    return Summary(
        cases=len(scores),
        errors=sum(s.error is not None for s in scores),
        result_match=result_match,
        result_match_pre=_rate(s.result_match for s in scores if s.stage is CaseStage.PRE_CLAIM),
        result_match_post=_rate(s.result_match for s in scores if s.stage is CaseStage.POST_CLAIM),
        findings_match=Rate(
            sum(s.findings_matched for s in scores), sum(s.findings_expected for s in scores)
        ),
        planted_found=planted,
        false_alarms=sum(len(s.false_alarms) for s in scores),
        blocking_rated_likely=blocking,
        sources=sources,
        letter_audit_match=_rate(
            s.letter_audit_match for s in scores if s.letter_audit_match is not None
        ),
        targets_met={
            "result_match": _meets(result_match, RESULT_MATCH_TARGET),
            "planted_found": _meets(planted, PLANTED_FOUND_TARGET),
            "blocking_rated_likely": blocking <= BLOCKING_RATED_LIKELY_TARGET,
            "unsourced_findings": sources.unsourced <= UNSOURCED_FINDINGS_TARGET,
        },
    )


# ---------------------------------------------------------------- retrieval


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    case_id: str
    query: str
    mode: str
    relevant_pages: tuple[int, ...]
    retrieved_pages: tuple[int, ...]

    @property
    def rank(self) -> int | None:
        """1-based rank of the first retrieved chunk on a relevant page, if any."""
        for position, page in enumerate(self.retrieved_pages, start=1):
            if page in self.relevant_pages:
                return position
        return None


@dataclass(frozen=True, slots=True)
class RetrievalSummary:
    mode: str
    hit_rate: Rate
    mean_reciprocal_rank: float | None


def summarise_retrieval(results: Sequence[RetrievalResult]) -> list[RetrievalSummary]:
    summaries: list[RetrievalSummary] = []
    for mode in sorted({result.mode for result in results}):
        mine = [result for result in results if result.mode == mode]
        ranks = [result.rank for result in mine]
        reciprocal = [0.0 if rank is None else 1 / rank for rank in ranks]
        summaries.append(
            RetrievalSummary(
                mode=mode,
                hit_rate=_rate(rank is not None for rank in ranks),
                mean_reciprocal_rank=sum(reciprocal) / len(reciprocal) if reciprocal else None,
            )
        )
    return summaries


# ---------------------------------------------------------------- chat-app baseline


@dataclass(frozen=True, slots=True)
class BaselineEntry:
    """One manually entered chat-app answer: its result and the fields it said disagree."""

    result: str | None
    planted_errors_found: tuple[FieldName, ...] = ()
    notes: str = ""


@dataclass(frozen=True, slots=True)
class BaselineScore:
    case_id: str
    expected: str
    actual: str | None
    result_match: bool
    planted_found: int
    planted: int
    false_alarms: int


def score_baseline(case: EvaluationCase, entry: BaselineEntry) -> BaselineScore:
    planted = set(case.labels.planted_errors)
    named = set(entry.planted_errors_found)
    return BaselineScore(
        case_id=case.id,
        expected=case.labels.result.value,
        actual=entry.result,
        result_match=entry.result == case.labels.result.value,
        planted_found=len(planted & named),
        planted=len(planted),
        false_alarms=len(named - planted),
    )
