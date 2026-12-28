"""Plain-language explanations of findings ("code decides, AI explains").

An explanation is kept only if its quote is in the clause text, it adds no number that the finding
and the clause do not contain, and it does not say what happens to the claim. Otherwise the
finding is shown without one; the frontend words every finding from its reason code anyway.
Explanations are optional: a provider failure here does not fail the analysis.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.errors import ExternalServiceError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import Finding
from app.domain.enums import CheckOutcome, PromptName, SourceKind
from app.domain.evidence import new_numbers, quote_in_text
from app.domain.plan_mentions import contains_phrase
from app.domain.ports import AIService, ExplainedFinding
from app.domain.rules.base import OUTCOME_SEVERITY
from app.domain.value_objects import SourceRef
from app.services.document_text import page_label

logger = logging.getLogger(__name__)

EXPLAINED_OUTCOMES: Final = frozenset(
    {CheckOutcome.BLOCKING, CheckOutcome.OPEN_CONDITION, CheckOutcome.SATISFIED}
)


class _Explanation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    explanation: str
    clause_quote: str


def describe(finding: Finding) -> str:
    """The finding as given to the model (and as the allowed source of numbers)."""
    return json.dumps(
        {
            "type": finding.finding_type.value,
            "outcome": finding.outcome.value,
            "reason": finding.reason.value,
            "deduction": None if finding.deduction is None else str(finding.deduction.amount),
            "details": {key: str(value) for key, value in finding.details.items()},
        },
        ensure_ascii=False,
    )


class Explainer:
    def __init__(
        self, ai: AIService, quote_threshold: float, max_findings: int, never_say: Sequence[str]
    ) -> None:
        self._ai = ai
        self._threshold = quote_threshold
        self._max = max_findings
        self._never_say = never_say

    def explain(
        self, findings: Sequence[Finding], clause_texts: Mapping[SourceRef, str]
    ) -> list[ExplainedFinding]:
        chosen = self._choose(findings, clause_texts)
        return [
            ExplainedFinding(
                finding,
                (self._explain_one(finding, *chosen[index]) if index in chosen else None),
            )
            for index, finding in enumerate(findings)
        ]

    def _choose(
        self, findings: Sequence[Finding], clause_texts: Mapping[SourceRef, str]
    ) -> dict[int, tuple[SourceRef, str]]:
        """Most severe findings first, each with the policy clause it cites."""
        candidates: list[tuple[int, int, SourceRef, str]] = []
        for index, finding in enumerate(findings):
            if finding.outcome not in EXPLAINED_OUTCOMES:
                continue
            clause = next(
                (
                    (source, clause_texts[source])
                    for source in finding.sources
                    if source.kind is SourceKind.POLICY and source in clause_texts
                ),
                None,
            )
            if clause is not None:
                candidates.append((OUTCOME_SEVERITY.index(finding.outcome), index, *clause))
        candidates.sort(key=lambda item: (item[0], item[1]))
        return {index: (source, text) for _, index, source, text in candidates[: self._max]}

    def _explain_one(self, finding: Finding, source: SourceRef, clause_text: str) -> str | None:
        description = describe(finding)
        try:
            output = self._ai.generate_json(
                PromptName.EXPLAIN_CLAUSE,
                {
                    "finding": description,
                    "clause_source": "Policy " + page_label(source.page, source.section),
                    "clause_text": clause_text,
                },
            )
            result = _Explanation.model_validate(output)
        except (ExternalServiceError, ValidationError) as exc:
            logger.warning(
                "Explanation skipped",
                extra={CONTEXT_KEY: {"reason": finding.reason.value, "error": type(exc).__name__}},
            )
            return None
        text = result.explanation.strip()
        if (
            not text
            or not quote_in_text(result.clause_quote, clause_text, self._threshold)
            or new_numbers(text, (description, clause_text))
            or contains_phrase(text, self._never_say)
        ):
            logger.info(
                "Explanation failed the evidence check",
                extra={CONTEXT_KEY: {"reason": finding.reason.value}},
            )
            return None
        return text
