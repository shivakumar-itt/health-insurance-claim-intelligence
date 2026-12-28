"""Rejection-letter audit: read the insurer's statements, find the clause each relies on, mark each
statement from the rules engine's findings, and draft a grievance only when there are grounds."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel, ConfigDict

from app.core.logging import CONTEXT_KEY
from app.domain.analysis_config import STATEMENT_PLACEHOLDER, AnalysisConfig
from app.domain.entities import Finding
from app.domain.enums import (
    CheckOutcome,
    DocumentType,
    LetterAuditStatus,
    PolicyQuestion,
    PromptName,
    RejectionBasis,
)
from app.domain.evidence import new_numbers
from app.domain.ports import AIService, PolicyChunk
from app.domain.rules.result_rules import (
    FINDING_TYPES_BY_BASIS,
    assess_rejection_basis,
    audit_status_for,
)
from app.domain.value_objects import SourceRef
from app.services.case_workflow import ReadDocument
from app.services.clause_check import ClauseChecker
from app.services.document_text import (
    TextChunk,
    chunks_within,
    locate_quote,
    marked_text,
    page_texts,
)
from app.services.model_output import validated_output
from app.services.policy_index import RetrievalService

logger = logging.getLogger(__name__)

LIST_SEPARATOR: Final = "\n"
QUERY_SEPARATOR: Final = " "


@dataclass(frozen=True, slots=True)
class LetterStatement:
    text: str
    source: SourceRef
    basis: RejectionBasis
    cited_clause: str | None


@dataclass(frozen=True, slots=True)
class LetterReading:
    insurer_reason: str | None  # the model's one-sentence summary (no new numbers allowed)
    statements: tuple[LetterStatement, ...]


@dataclass(frozen=True, slots=True)
class AuditedStatement:
    statement: LetterStatement
    status: LetterAuditStatus
    basis_outcome: CheckOutcome
    clause: SourceRef | None  # the policy clause found to back the statement, if any
    clause_text: str | None


class _Statement(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str
    page: int | None = None
    basis: str
    cited_clause: str | None = None


class _Letter(BaseModel):
    model_config = ConfigDict(extra="ignore")

    insurer_reason: str | None = None
    statements: list[_Statement]


class LetterReader:
    def __init__(self, ai: AIService, quote_threshold: float, max_chars: int) -> None:
        self._ai = ai
        self._threshold = quote_threshold
        self._max_chars = max_chars

    def read(self, chunks: Sequence[TextChunk], document_id: str | None) -> LetterReading:
        pages = page_texts(chunks)
        letter_text = marked_text(pages, self._max_chars)
        output = self._ai.generate_json(
            PromptName.AUDIT_LETTER,
            {
                "allowed_bases": LIST_SEPARATOR.join(basis.value for basis in RejectionBasis),
                "letter_text": letter_text,
            },
        )
        letter = validated_output(_Letter, output, "letter reading")
        located = (self._statement(item, chunks, document_id) for item in letter.statements)
        statements = tuple(statement for statement in located if statement is not None)
        if len(statements) < len(letter.statements):
            logger.info(
                "Letter statements failed the evidence check",
                extra={CONTEXT_KEY: {"dropped": len(letter.statements) - len(statements)}},
            )
        reason = (letter.insurer_reason or "").strip()
        keep_reason = bool(reason) and not new_numbers(reason, (letter_text,))
        return LetterReading(reason if keep_reason else None, statements)

    def _statement(
        self, item: _Statement, chunks: Sequence[TextChunk], document_id: str | None
    ) -> LetterStatement | None:
        """The statement with its page; None if it was not copied from the letter."""
        located = locate_quote(item.text, item.page, chunks, self._threshold)
        if located is None:
            return None
        return LetterStatement(
            text=item.text.strip(),
            source=SourceRef.document_page(
                DocumentType.REJECTION_LETTER, located.page, document_id
            ),
            basis=(
                RejectionBasis(item.basis)
                if item.basis in RejectionBasis.__members__
                else RejectionBasis.OTHER
            ),
            cited_clause=(item.cited_clause or "").strip() or None,
        )


class AccidentReader:
    """Where the claim papers say that the treatment followed an accident: a policy may lift a
    waiting period for accidents. The upload form does not ask it."""

    def __init__(self, checker: ClauseChecker, config: AnalysisConfig, max_chars: int) -> None:
        self._checker = checker
        self._config = config
        self._max_chars = max_chars

    def find(
        self, statements: Sequence[LetterStatement], papers: Sequence[ReadDocument]
    ) -> SourceRef | None:
        """Asked only if the letter gives a waiting period as a reason: else it changes nothing."""
        if all(item.basis is not RejectionBasis.WAITING_PERIOD for item in statements):
            return None
        ordered = [
            paper
            for doc_type in self._config.accident_papers
            for paper in papers
            if paper.document.doc_type is doc_type
        ]
        chunks = chunks_within((c for paper in ordered for c in paper.chunks), self._max_chars)
        question = self._config.questions[PolicyQuestion.ACCIDENT_IN_CLAIM_PAPERS]
        found = self._checker.paper_stating(question.statement, chunks)
        return next(
            (
                SourceRef.document_page(paper.document.doc_type, found.page, paper.document_id)
                for paper in ordered
                if found is not None and any(chunk is found for chunk in paper.chunks)
            ),
            None,
        )


class LetterAuditor:
    """Finds the clause behind each statement and marks it from the rules engine's findings."""

    def __init__(
        self, retrieval: RetrievalService, checker: ClauseChecker, config: AnalysisConfig
    ) -> None:
        self._retrieval = retrieval
        self._checker = checker
        self._config = config

    def locate_clause(
        self, policy_id: str, statement: LetterStatement
    ) -> tuple[SourceRef | None, PolicyChunk | None]:
        query = QUERY_SEPARATOR.join(
            part for part in (statement.cited_clause, statement.text) if part
        )
        chunks = self._retrieval.search(policy_id, query)
        question = self._config.questions[PolicyQuestion.CLAUSE_SUPPORTS_STATEMENT]
        answer = self._checker.ask(
            question.statement.replace(STATEMENT_PLACEHOLDER, statement.text), chunks
        )
        return answer.source, answer.chunk

    def audit(
        self,
        statements: Sequence[LetterStatement],
        clauses: Sequence[tuple[SourceRef | None, PolicyChunk | None]],
        findings: Sequence[Finding],
    ) -> tuple[AuditedStatement, ...]:
        audited: list[AuditedStatement] = []
        for statement, (source, chunk) in zip(statements, clauses, strict=True):
            outcome = assess_rejection_basis(statement.basis, findings)
            audited.append(
                AuditedStatement(
                    statement=statement,
                    status=audit_status_for(outcome),
                    basis_outcome=outcome,
                    clause=source,
                    clause_text=None if chunk is None else chunk.text,
                )
            )
        return tuple(audited)


def grounds_for(
    audited: Sequence[AuditedStatement], findings: Sequence[Finding]
) -> list[tuple[AuditedStatement, tuple[Finding, ...]]]:
    """Each contradicted statement with the satisfied findings that contradict it."""
    grounds: list[tuple[AuditedStatement, tuple[Finding, ...]]] = []
    for item in audited:
        if item.status is not LetterAuditStatus.CONTRADICTED:
            continue
        types = FINDING_TYPES_BY_BASIS[item.statement.basis]
        backing = tuple(
            f for f in findings if f.finding_type in types and f.outcome is CheckOutcome.SATISFIED
        )
        grounds.append((item, backing))
    return grounds
