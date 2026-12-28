"""The chat-app baseline: export each case for a general AI chat app, and load the answers that
were entered by hand in baseline_chat_app.yaml (nothing is sent to a chat app automatically)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import FieldName, Likelihood, PostClaimResult
from tests.evaluation.case_set import CaseSet, EvaluationCase
from tests.evaluation.documents import paper_pdf, policy_pdf
from tests.evaluation.scoring import BaselineEntry

BASELINE_FILE: Final = Path(__file__).with_name("baseline_chat_app.yaml")
QUESTION_FILE: Final = "question.txt"
DETAILS_HEADING: Final = "Details:"


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: Likelihood | PostClaimResult | None = None
    planted_errors_found: list[FieldName] = []
    notes: str = ""


class BaselineFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str | None = None
    model: str | None = None
    date: str | None = None
    cases: dict[str, _Entry] = Field(default_factory=dict)

    def entries(self) -> dict[str, BaselineEntry]:
        """Only the cases that have an answer entered."""
        return {
            case_id: BaselineEntry(
                result=entry.result.value,
                planted_errors_found=tuple(entry.planted_errors_found),
                notes=entry.notes,
            )
            for case_id, entry in self.cases.items()
            if entry.result is not None
        }


def load_baseline(path: Path = BASELINE_FILE) -> BaselineFile:
    with path.open(encoding="utf-8") as handle:
        return BaselineFile.model_validate(yaml.safe_load(handle) or {})


def _question(case_set: CaseSet, case: EvaluationCase) -> str:
    details = case.details.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    lines = [f"- {key.replace('_', ' ')}: {value}" for key, value in details.items()]
    return "\n".join([case_set.baseline_questions[case.stage], "", DETAILS_HEADING, *lines, ""])


def export_cases(case_set: CaseSet, cases: list[EvaluationCase], folder: Path) -> list[Path]:
    """Write, per case, the policy, the papers and the question to give the chat app."""
    written: list[Path] = []
    for case in cases:
        target = folder / case.id
        target.mkdir(parents=True, exist_ok=True)
        policy = case_set.policies[case.policy]
        (target / policy.file_name).write_bytes(policy_pdf(policy))
        for index, paper in enumerate(case.papers, start=1):
            name = f"{index}-{paper.type.value.lower()}.pdf"
            (target / name).write_bytes(paper_pdf(paper))
        (target / QUESTION_FILE).write_text(_question(case_set, case), encoding="utf-8")
        written.append(target)
    return written
