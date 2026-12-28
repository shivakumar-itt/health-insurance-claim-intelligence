"""Grievance draft, written only when the result is GROUNDS_TO_CHALLENGE.

The draft is built from checked grounds only, each with its source. A draft that contains a
number not present in the grounds or the insurer's reason is discarded (returned as None).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Final

from app.core.errors import ExternalServiceError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import Finding
from app.domain.enums import PromptName, SourceKind
from app.domain.evidence import new_numbers
from app.domain.ports import AIService
from app.domain.value_objects import SourceRef
from app.services.explainer import describe
from app.services.letter_audit import AuditedStatement

logger = logging.getLogger(__name__)

GROUND_SEPARATOR: Final = "\n"
NO_REASON_GIVEN: Final = "(not stated clearly in the letter)"


def source_label(source: SourceRef) -> str:
    if source.kind is SourceKind.POLICY:
        section = f", {source.section}" if source.section else ""
        return f"policy page {source.page}{section}"
    return f"{source.document_type.value.replace('_', ' ').lower()} page {source.page}"


def ground_lines(grounds: Sequence[tuple[AuditedStatement, tuple[Finding, ...]]]) -> str:
    lines: list[str] = []
    for item, findings in grounds:
        statement = item.statement
        lines.append(f'- The letter says: "{statement.text}" ({source_label(statement.source)}).')
        lines.extend(
            f"  Checked finding: {describe(finding)}; sources: "
            + "; ".join(source_label(source) for source in finding.sources)
            for finding in findings
        )
    return GROUND_SEPARATOR.join(lines)


class GrievanceDrafter:
    def __init__(self, ai: AIService) -> None:
        self._ai = ai

    def draft(
        self,
        insurer_reason: str | None,
        grounds: Sequence[tuple[AuditedStatement, tuple[Finding, ...]]],
    ) -> str | None:
        if not grounds:
            return None
        reason = insurer_reason or NO_REASON_GIVEN
        lines = ground_lines(grounds)
        try:
            text = self._ai.generate_text(
                PromptName.DRAFT_GRIEVANCE, {"insurer_reason": reason, "grounds": lines}
            ).strip()
        except ExternalServiceError as exc:
            logger.warning(
                "Grievance draft skipped", extra={CONTEXT_KEY: {"error": type(exc).__name__}}
            )
            return None
        if not text or new_numbers(text, (lines, reason)):
            logger.info("Grievance draft failed the evidence check")
            return None
        return text
