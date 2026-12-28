from __future__ import annotations

import json
from pathlib import Path

from app.domain.enums import FieldName, Likelihood
from tests.evaluation.case_set import load_case_set
from tests.evaluation.reporting import EvaluationReport, RunInfo, render_markdown, write_report
from tests.evaluation.scoring import (
    BaselineScore,
    RetrievalResult,
    SystemOutcome,
    score_case,
    summarise,
    summarise_retrieval,
)
from tests.unit.evaluation.reports import mismatch, report


def _report() -> EvaluationReport:
    case = load_case_set().select(["PRE-10"])[0]
    score = score_case(
        case,
        SystemOutcome(
            case.id, report(Likelihood.UNCERTAIN, consistency=[mismatch(FieldName.PATIENT_NAME)])
        ),
    )
    retrieval = [RetrievalResult("PRE-10", "co-payment", "hybrid", (5,), (5, 1))]
    return EvaluationReport(
        info=RunInfo("Evaluation: test", "2026-12-14T00:00:00+00:00", "v1", "hybrid", "fake"),
        scores=[score],
        summary=summarise([score]),
        retrieval=retrieval,
        retrieval_summary=summarise_retrieval(retrieval),
        baseline=[BaselineScore("PRE-10", "UNCERTAIN", "LIKELY", False, 0, 2, 1)],
        baseline_tool="Example chat app",
    )


def test_markdown_lists_expected_and_actual_per_case_and_the_targets() -> None:
    text = render_markdown(_report())
    assert "## Summary" in text
    assert "| Results match the hand label | at least 90% | 100% (1/1) | yes |" in text
    assert "| Planted errors found | at least 90%" in text
    assert "| PRE-10 | UNCERTAIN | UNCERTAIN | yes | 0/1 | 1/2 |" in text
    assert "## Retrieval: dense-only compared with hybrid" in text
    assert "| hybrid | 100% (1/1) | 1.00 |" in text
    assert "Chat app: Example chat app." in text
    assert "Chat app results matching the label: 0/1." in text


def test_empty_sections_are_left_out() -> None:
    text = render_markdown(EvaluationReport(info=RunInfo("Evaluation: empty", "t", "v1")))
    assert "## Summary" not in text
    assert "## Cases" not in text
    assert "synthetic" in text


def test_write_report_writes_markdown_and_parseable_json(tmp_path: Path) -> None:
    markdown, data = write_report(_report(), tmp_path / "out", "system-test")
    assert markdown.read_text(encoding="utf-8").startswith("# Evaluation: test")
    payload = json.loads(data.read_text(encoding="utf-8"))
    assert payload["cases"][0]["case_id"] == "PRE-10"
    assert payload["cases"][0]["planted_found"] == ["PATIENT_NAME"]
    assert payload["summary"]["targets_met"]["result_match"] is True
    assert payload["retrieval"][0]["rank"] == 1
    assert payload["baseline_tool"] == "Example chat app"
