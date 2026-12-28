from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.domain.enums import FieldName
from tests.evaluation.baseline import QUESTION_FILE, export_cases, load_baseline
from tests.evaluation.case_set import load_case_set


def test_the_shipped_template_has_every_case_and_no_answers() -> None:
    baseline = load_baseline()
    assert set(baseline.cases) == {case.id for case in load_case_set().cases}
    assert baseline.entries() == {}


def test_only_answered_cases_become_entries(tmp_path: Path) -> None:
    path = tmp_path / "baseline.yaml"
    path.write_text(
        "tool: Example chat app\n"
        "cases:\n"
        "  PRE-10: {result: UNCERTAIN, planted_errors_found: [PATIENT_NAME]}\n"
        "  PRE-01: {result: null}\n",
        encoding="utf-8",
    )
    entries = load_baseline(path).entries()
    assert list(entries) == ["PRE-10"]
    assert entries["PRE-10"].result == "UNCERTAIN"
    assert entries["PRE-10"].planted_errors_found == (FieldName.PATIENT_NAME,)


def test_an_unknown_result_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "baseline.yaml"
    path.write_text("cases:\n  PRE-01: {result: PROBABLY}\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_baseline(path)


def test_export_writes_the_policy_papers_and_question(tmp_path: Path) -> None:
    case_set = load_case_set()
    case = case_set.select(["POST-01"])[0]
    [folder] = export_cases(case_set, [case], tmp_path)
    names = sorted(p.name for p in folder.iterdir())
    assert case_set.policies[case.policy].file_name in names
    assert QUESTION_FILE in names
    papers = [n for n in names if n[0].isdigit()]
    assert len(papers) == len(case.papers)
    assert all((folder / n).read_bytes().startswith(b"%PDF-") for n in papers)
    question = (folder / QUESTION_FILE).read_text(encoding="utf-8")
    assert question.startswith(case_set.baseline_questions[case.stage])
    assert "Details:" in question
