"""Evaluation reports: a readable Markdown file and a JSON file with the same numbers.

For each case the report lists the expected and the actual result (project document, section 18),
then the totals against the targets of section 21.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Final

from tests.evaluation.scoring import (
    BLOCKING_RATED_LIKELY_TARGET,
    PLANTED_FOUND_TARGET,
    RESULT_MATCH_TARGET,
    UNSOURCED_FINDINGS_TARGET,
    BaselineScore,
    CaseScore,
    Rate,
    RetrievalResult,
    RetrievalSummary,
    Summary,
)

PERCENT: Final = 100
YES: Final = "yes"
NO: Final = "no"
NONE: Final = "-"


@dataclass(frozen=True, slots=True)
class RunInfo:
    title: str
    started_at: str
    case_set_version: str
    retrieval_mode: str | None = None
    model: str | None = None
    notes: tuple[str, ...] = ()


@dataclass(slots=True)
class EvaluationReport:
    info: RunInfo
    scores: Sequence[CaseScore] = ()
    summary: Summary | None = None
    retrieval: Sequence[RetrievalResult] = ()
    retrieval_summary: Sequence[RetrievalSummary] = ()
    baseline: Sequence[BaselineScore] = ()
    baseline_tool: str | None = None


def _pct(rate: Rate) -> str:
    value = rate.value
    if value is None:
        return NONE
    return f"{value * PERCENT:.0f}% ({rate.hits}/{rate.total})"


def _yes_no(flag: bool | None) -> str:
    if flag is None:
        return NONE
    return YES if flag else NO


def _names(items: Sequence[object]) -> str:
    return ", ".join(str(getattr(item, "value", item)) for item in items) or NONE


def _case_table(scores: Sequence[CaseScore]) -> list[str]:
    lines = [
        "| Case | Expected | Actual | Match | Findings | Planted found | False alarms | "
        "Letter audit | Unsourced | Missing findings / error |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        problem = s.error or _names(s.missing_findings)
        lines.append(
            f"| {s.case_id} | {s.expected} | {s.actual or NONE} | {_yes_no(s.result_match)} | "
            f"{s.findings_matched}/{s.findings_expected} | "
            f"{len(s.planted_found)}/{len(s.planted)} | {_names(s.false_alarms)} | "
            f"{_yes_no(s.letter_audit_match)} | {s.sources.unsourced} | {problem} |"
        )
    return lines


def _summary(summary: Summary) -> list[str]:
    met = summary.targets_met
    sources = summary.sources
    return [
        "| Metric (project document, section 21) | Target | Result | Met |",
        "|---|---|---|---|",
        f"| Results match the hand label | at least {RESULT_MATCH_TARGET:.0%} | "
        f"{_pct(summary.result_match)} | {_yes_no(met.get('result_match'))} |",
        f"| - pre-claim | | {_pct(summary.result_match_pre)} | |",
        f"| - post-claim | | {_pct(summary.result_match_post)} | |",
        f"| Planted errors found | at least {PLANTED_FOUND_TARGET:.0%}, few false alarms | "
        f"{_pct(summary.planted_found)}, {summary.false_alarms} false alarm(s) | "
        f"{_yes_no(met.get('planted_found'))} |",
        f"| Blocking clauses rated as likely approval | {BLOCKING_RATED_LIKELY_TARGET} | "
        f"{summary.blocking_rated_likely} | {_yes_no(met.get('blocking_rated_likely'))} |",
        f"| Findings without a source (not marked not assessed) | {UNSOURCED_FINDINGS_TARGET} | "
        f"{sources.unsourced} of {sources.total} ({sources.sourced} sourced, "
        f"{sources.marked_not_assessed} marked not assessed) | "
        f"{_yes_no(met.get('unsourced_findings'))} |",
        f"| Coverage, waiting period and limit checks match the label | | "
        f"{_pct(summary.findings_match)} | |",
        f"| Letter audit statuses match the label | | {_pct(summary.letter_audit_match)} | |",
        f"| Cases that failed with an error | | {summary.errors} | |",
    ]


def _retrieval(report: EvaluationReport) -> list[str]:
    lines = [
        "| Mode | Hit rate (top k) | Mean reciprocal rank |",
        "|---|---|---|",
    ]
    for item in report.retrieval_summary:
        mrr = NONE if item.mean_reciprocal_rank is None else f"{item.mean_reciprocal_rank:.2f}"
        lines.append(f"| {item.mode} | {_pct(item.hit_rate)} | {mrr} |")
    lines += ["", "| Case | Mode | Relevant pages | Retrieved pages (in rank order) | Rank |"]
    lines.append("|---|---|---|---|---|")
    for result in report.retrieval:
        lines.append(
            f"| {result.case_id} | {result.mode} | {_names(result.relevant_pages)} | "
            f"{_names(result.retrieved_pages)} | {result.rank or NONE} |"
        )
    return lines


def _baseline(report: EvaluationReport) -> list[str]:
    system = {score.case_id: score for score in report.scores}
    lines = [
        f"Chat app: {report.baseline_tool or 'not named'}. Answers were entered by hand.",
        "",
        "| Case | Expected | Chat app | Match | Planted found | False alarms | System | Match |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for b in report.baseline:
        mine = system.get(b.case_id)
        lines.append(
            f"| {b.case_id} | {b.expected} | {b.actual or NONE} | {_yes_no(b.result_match)} | "
            f"{b.planted_found}/{b.planted} | {b.false_alarms} | "
            f"{NONE if mine is None else mine.actual or NONE} | "
            f"{NONE if mine is None else _yes_no(mine.result_match)} |"
        )
    matched = sum(b.result_match for b in report.baseline)
    lines += ["", f"Chat app results matching the label: {matched}/{len(report.baseline)}."]
    return lines


def render_markdown(report: EvaluationReport) -> str:
    info = report.info
    lines = [
        f"# {info.title}",
        "",
        f"- Started: {info.started_at}",
        f"- Case set version: {info.case_set_version}",
    ]
    if info.retrieval_mode:
        lines.append(f"- Retrieval used by the system: {info.retrieval_mode}")
    if info.model:
        lines.append(f"- Language model: {info.model}")
    lines += [f"- {note}" for note in info.notes]
    lines += [
        "",
        "All cases are synthetic. Targets are goals from the project document, not results.",
    ]
    if report.summary is not None:
        lines += ["", "## Summary", "", *_summary(report.summary)]
    if report.scores:
        lines += ["", "## Cases", "", *_case_table(report.scores)]
    if report.retrieval_summary:
        lines += ["", "## Retrieval: dense-only compared with hybrid", "", *_retrieval(report)]
    if report.baseline:
        lines += ["", "## Chat-app baseline", "", *_baseline(report)]
    return "\n".join(lines) + "\n"


def _jsonable(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    return getattr(value, "value", value)


def render_json(report: EvaluationReport) -> str:
    payload = {
        "info": asdict(report.info),
        "summary": None if report.summary is None else asdict(report.summary),
        "cases": [asdict(score) for score in report.scores],
        "retrieval": [{**asdict(r), "rank": r.rank} for r in report.retrieval],
        "retrieval_summary": [asdict(item) for item in report.retrieval_summary],
        "baseline": [asdict(item) for item in report.baseline],
        "baseline_tool": report.baseline_tool,
    }
    return json.dumps(_jsonable(payload), indent=2, default=str) + "\n"


def write_report(report: EvaluationReport, folder: Path, stem: str) -> tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    markdown = folder / f"{stem}.md"
    data = folder / f"{stem}.json"
    markdown.write_text(render_markdown(report), encoding="utf-8")
    data.write_text(render_json(report), encoding="utf-8")
    return markdown, data
