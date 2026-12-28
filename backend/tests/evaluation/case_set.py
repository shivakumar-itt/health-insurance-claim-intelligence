"""The evaluation set: synthetic policies and hand-labelled cases, loaded from cases.yaml.

Loading validates the whole file (types, enum names, references, the 10 + 10 split), so a broken
label stops the run before anything is sent to a model.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    DocumentType,
    FieldName,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
    RetrievalTopic,
    WaitingPeriodKind,
)

CASES_FILE: Final = Path(__file__).with_name("cases.yaml")
CASES_PER_STAGE: Final = 10


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Block(StrictModel):
    """One element of a policy page: a heading, a paragraph or a table (first row = header)."""

    h1: str | None = None
    h2: str | None = None
    p: str | None = None
    table: list[list[str]] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Block:
        given = [value for value in (self.h1, self.h2, self.p, self.table) if value is not None]
        if len(given) != 1:
            msg = "each block needs exactly one of h1, h2, p, table"
            raise ValueError(msg)
        return self


class PolicySpec(StrictModel):
    file_name: str = Field(min_length=1)
    pages: list[list[Block]] = Field(min_length=1)


class PaperSpec(StrictModel):
    type: DocumentType
    title: str = Field(min_length=1)
    lines: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def _not_policy(self) -> PaperSpec:
        if self.type is DocumentType.POLICY:
            msg = "the policy is given by `policy`, not as a paper"
            raise ValueError(msg)
        return self


class CaseDetailsSpec(StrictModel):
    """Union of the pre-claim and post-claim details; the stage decides which keys are allowed."""

    treatment: str | None = None
    planned_date: date | None = None
    estimated_cost: Decimal | None = None
    room_rent_per_day: Decimal | None = None
    stay_days: int | None = None
    pre_existing_condition: bool | None = None
    accident: bool = False
    non_disclosure_concern: bool = False


PRE_CLAIM_ONLY: Final = frozenset(
    {"planned_date", "estimated_cost", "stay_days", "accident", "non_disclosure_concern"}
)


class ExpectedFinding(StrictModel):
    type: FindingType
    outcome: CheckOutcome
    kind: WaitingPeriodKind | None = None


class RetrievalCheck(StrictModel):
    """A labelled search (a configured topic query, or literal text) and the pages answering it."""

    topic: RetrievalTopic | None = None
    query: str | None = None
    pages: list[int] = Field(min_length=1)

    @model_validator(mode="after")
    def _topic_or_query(self) -> RetrievalCheck:
        if (self.topic is None) == (self.query is None):
            msg = "give exactly one of topic or query"
            raise ValueError(msg)
        return self


class Labels(StrictModel):
    result: Likelihood | PostClaimResult
    rationale: str = Field(min_length=1)
    findings: list[ExpectedFinding]
    blocking: bool
    planted_errors: list[FieldName]
    letter_audit: list[LetterAuditStatus] = []
    retrieval: list[RetrievalCheck] = Field(min_length=1)


class EvaluationCase(StrictModel):
    id: str = Field(pattern=r"^(PRE|POST)-\d{2}$")
    stage: CaseStage
    title: str = Field(min_length=1)
    policy: str
    details: CaseDetailsSpec
    papers: list[PaperSpec] = Field(min_length=1)
    labels: Labels

    @model_validator(mode="after")
    def _stage_consistent(self) -> EvaluationCase:
        pre = self.stage is CaseStage.PRE_CLAIM
        if pre != isinstance(self.labels.result, Likelihood):
            msg = f"{self.id}: the expected result does not belong to stage {self.stage}"
            raise ValueError(msg)
        letters = sum(paper.type is DocumentType.REJECTION_LETTER for paper in self.papers)
        if pre and (letters or self.labels.letter_audit or not self.details.treatment):
            msg = f"{self.id}: a pre-claim case needs a treatment and no letter or letter labels"
            raise ValueError(msg)
        if not pre:
            given = self.details.model_dump(exclude_defaults=True).keys()
            if letters != 1 or not self.labels.letter_audit or PRE_CLAIM_ONLY & set(given):
                msg = (
                    f"{self.id}: a post-claim case needs one letter, letter labels, no plan details"
                )
                raise ValueError(msg)
        return self


class CaseSet(StrictModel):
    version: str = Field(min_length=1)
    baseline_questions: dict[CaseStage, str]
    policies: dict[str, PolicySpec]
    cases: list[EvaluationCase]

    @model_validator(mode="after")
    def _references_and_split(self) -> CaseSet:
        ids = Counter(case.id for case in self.cases)
        duplicates = sorted(case_id for case_id, count in ids.items() if count > 1)
        if duplicates:
            msg = f"duplicate case ids: {duplicates}"
            raise ValueError(msg)
        for case in self.cases:
            policy = self.policies.get(case.policy)
            if policy is None:
                msg = f"{case.id}: unknown policy {case.policy}"
                raise ValueError(msg)
            pages = {page for check in case.labels.retrieval for page in check.pages}
            if max(pages) > len(policy.pages):
                msg = f"{case.id}: a retrieval label names a page the policy does not have"
                raise ValueError(msg)
        if set(self.baseline_questions) != set(CaseStage):
            msg = "baseline_questions needs one question per stage"
            raise ValueError(msg)
        stages = Counter(case.stage for case in self.cases)
        if stages != {CaseStage.PRE_CLAIM: CASES_PER_STAGE, CaseStage.POST_CLAIM: CASES_PER_STAGE}:
            msg = f"expected {CASES_PER_STAGE} cases per stage, found {dict(stages)}"
            raise ValueError(msg)
        return self

    def select(self, ids: list[str] | None) -> list[EvaluationCase]:
        if not ids:
            return list(self.cases)
        known = {case.id for case in self.cases}
        unknown = sorted(set(ids) - known)
        if unknown:
            msg = f"unknown case ids: {unknown}"
            raise ValueError(msg)
        return [case for case in self.cases if case.id in ids]


def load_case_set(path: Path = CASES_FILE) -> CaseSet:
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    return CaseSet.model_validate(raw)
