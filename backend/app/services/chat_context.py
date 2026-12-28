"""What the chat may use to answer a question: the stored report split into labelled items.

The model cites these labels, so every answer can be traced to the sources of the items it used.
Document ids, rule-file versions and similarity scores are left out: they explain nothing to the
user.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from app.domain.entities import Case
from app.domain.plans import PlanSourceRef
from app.domain.ports import PolicyChunk
from app.domain.value_objects import SourceRef
from app.services.document_text import page_label
from app.services.report import AnalysisReport, SourceOut

ITEM_SEPARATOR: Final = "\n\n"

REF_RESULT: Final = "RESULT"
REF_CHECKLIST: Final = "CHECKLIST"
REF_GUIDANCE: Final = "GUIDANCE"
REF_LIMITS: Final = "LIMITS"
REF_GRIEVANCE: Final = "GRIEVANCE"
FINDING_PREFIX: Final = "F"
CONSISTENCY_PREFIX: Final = "C"
LETTER_PREFIX: Final = "L"
POLICY_PREFIX: Final = "P"


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    ref: str
    text: str
    sources: tuple[SourceRef, ...] = ()
    clause: str | None = None  # passages of documents only: citing one needs a quote from this
    plan_id: str | None = None  # a plan on the website; None: the user's own claim
    plan_sources: tuple[PlanSourceRef, ...] = ()
    question_words: tuple[str, ...] = ()  # words of the question that this passage has

    def labelled(self) -> str:
        return f"[{self.ref}] {self.text}"


@dataclass(frozen=True, slots=True)
class AskedPlans:
    """Plans that the answer to a question about plans in general should have."""

    ids: tuple[str, ...] = ()
    one_is_enough: bool = False  # "any other plan?"; else a list should have all of them


NO_ASKED_PLANS: Final = AskedPlans()


def labelled_text(items: Iterable[EvidenceItem]) -> str:
    return ITEM_SEPARATOR.join(item.labelled() for item in items)


def case_items(case: Case, report: AnalysisReport) -> list[EvidenceItem]:
    """The whole report (and the facts entered in the form) as labelled items."""
    return [
        EvidenceItem(REF_RESULT, _result_text(case, report)),
        *_finding_items(report),
        *_consistency_items(report),
        *_letter_items(report),
        *_closing_items(report),
    ]


def policy_items(chunks: Sequence[PolicyChunk]) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            f"{POLICY_PREFIX}{number}",
            f"Policy {page_label(chunk.page, chunk.section)}\n{chunk.text}",
            (SourceRef.policy_page(chunk.page, chunk.section),),
            clause=chunk.text,
        )
        for number, chunk in enumerate(chunks, start=1)
    ]


def _result_text(case: Case, report: AnalysisReport) -> str:
    treatment_date = case.treatment_date
    return _json(
        {
            "stage": report.stage.value,
            "result": report.result.value,
            "treatment": case.treatment,
            "treatmentDate": None if treatment_date is None else treatment_date.isoformat(),
            "detailsEnteredByUser": case.details,
            "payableEstimate": (
                None
                if report.payable_estimate is None
                else report.payable_estimate.model_dump(mode="json", by_alias=True)
            ),
            "reasonGivenByInsurer": report.insurer_reason,
        }
    )


def _finding_items(report: AnalysisReport) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            f"{FINDING_PREFIX}{number}",
            _json(
                {
                    **finding.model_dump(mode="json", by_alias=True, exclude={"sources"}),
                    "sources": [_source_text(source) for source in finding.sources],
                }
            ),
            _source_refs(finding.sources),
        )
        for number, finding in enumerate(report.findings, start=1)
    ]


def _consistency_items(report: AnalysisReport) -> list[EvidenceItem]:
    return [
        EvidenceItem(
            f"{CONSISTENCY_PREFIX}{number}",
            _json(
                {
                    "field": item.field.value,
                    "status": item.status.value,
                    "reason": item.reason.value,
                    "values": [
                        {"value": value.value, "source": _source_text(value.source)}
                        for value in item.values
                    ],
                }
            ),
            _source_refs(value.source for value in item.values),
        )
        for number, item in enumerate(report.consistency, start=1)
    ]


def _letter_items(report: AnalysisReport) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []
    for number, statement in enumerate(report.letter_audit, start=1):
        clause = statement.clause_source
        items.append(
            EvidenceItem(
                f"{LETTER_PREFIX}{number}",
                _json(
                    {
                        "insurerStatement": statement.text,
                        "basis": statement.basis.value,
                        "citedClause": statement.cited_clause,
                        "status": statement.status.value,
                        "source": _source_text(statement.source),
                        "policyClause": None if clause is None else _source_text(clause),
                    }
                ),
                _source_refs(s for s in (statement.source, clause) if s is not None),
            )
        )
    return items


def _closing_items(report: AnalysisReport) -> list[EvidenceItem]:
    items = [
        EvidenceItem(
            REF_CHECKLIST,
            _json(
                [{"document": item.text, "provided": item.provided} for item in report.checklist]
            ),
        ),
        EvidenceItem(
            REF_GUIDANCE,
            _json(
                {
                    "alerts": [item.text for item in report.alerts],
                    "missingEvidence": [item.text for item in report.missing_evidence],
                    "nextSteps": [item.text for item in report.next_steps],
                }
            ),
        ),
        EvidenceItem(
            REF_LIMITS,
            _json(
                {
                    "rulesNotVerified": [rule.value for rule in report.unverified_rules],
                    "policyTermsNotFound": [term.value for term in report.policy_terms_not_found],
                }
            ),
        ),
    ]
    if report.grievance_draft:
        items.append(EvidenceItem(REF_GRIEVANCE, report.grievance_draft))
    return items


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _source_text(source: SourceOut) -> str:
    return f"{source.document_type.value} {page_label(source.page, source.section)}"


def _source_refs(sources: Iterable[SourceOut]) -> tuple[SourceRef, ...]:
    return tuple(
        SourceRef(
            kind=source.kind,
            document_type=source.document_type,
            page=source.page,
            document_id=source.document_id,
            section=source.section,
        )
        for source in sources
    )
