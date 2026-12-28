"""Questions about a finished analysis, and about plans on the website while looking at it.

The model sees only this case's report, clauses found in this case's policy, the latest messages
and, if the question concerns them, the website's plans. How answers are checked is in
``chat_answering``. The analysis itself is never changed.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Sequence
from typing import Final

from app.core.errors import ConflictError, NotFoundError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import Case, ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from app.domain.ports import CaseRepository, ChatRepository, PolicyChunk
from app.services.case_workflow import Clock
from app.services.chat_answering import (
    NOTHING,
    ChatAnswerer,
    ChatLimits,
    CheckedAnswer,
    conversation_text,
    valid_question,
)
from app.services.chat_context import NO_ASKED_PLANS, case_items, labelled_text, policy_items
from app.services.plan_advice import PlanAdvisor
from app.services.plan_chat import with_plan_links
from app.services.plan_evidence import PlanEvidenceService
from app.services.policy_index import RetrievalService
from app.services.report import AnalysisReport

logger = logging.getLogger(__name__)

QUERY_SEPARATOR: Final = " "
CASE_KINDS: Final = frozenset(
    {
        ChatOutcome.ANSWERED,
        ChatOutcome.NOT_IN_CASE,
        ChatOutcome.NEW_ANALYSIS_NEEDED,
        ChatOutcome.NOT_IN_PLANS,
        ChatOutcome.PLAN_CHOICE,
        ChatOutcome.ADVICE,
        ChatOutcome.SMALL_TALK,
        ChatOutcome.EXPLAINED,
        ChatOutcome.OFF_TOPIC,
        ChatOutcome.UNCLEAR,
        ChatOutcome.UNSAFE,
        ChatOutcome.URGENT,
    }
)


class ChatService:
    def __init__(
        self,
        *,
        cases: CaseRepository,
        messages: ChatRepository,
        retrieval: RetrievalService,
        plans: PlanEvidenceService,
        answerer: ChatAnswerer,
        advisor: PlanAdvisor,
        limits: ChatLimits,
        clock: Clock,
    ) -> None:
        self._cases = cases
        self._messages = messages
        self._retrieval = retrieval
        self._plans = plans
        self._answerer = answerer
        self._advisor = advisor
        self._limits = limits
        self._clock = clock

    @property
    def question_max_chars(self) -> int:
        return self._limits.question_max_chars

    def history(self, case_id: uuid.UUID) -> list[ChatMessage]:
        """The latest messages of the case, oldest first."""
        self._case(case_id)
        return self._messages.list_latest(case_id, self._limits.list_limit)

    def ask(self, case_id: uuid.UUID, question: str) -> ChatMessage:
        """Answer and store one question. Nothing is stored if the language model fails."""
        asked = valid_question(question, self._limits)
        case = self._case(case_id)
        if case.report is None:
            msg = "This case has no finished analysis to ask about"
            raise ConflictError(msg)
        report = AnalysisReport.model_validate(case.report)
        earlier = self._messages.list_latest(case_id, self._limits.remembered_messages)
        checked = self._advisor.reply(
            asked,
            earlier,
            lambda: self._answer(case, report, asked, self._limits.context(earlier)),
        )
        message = ChatMessage(
            id=uuid.uuid4(),
            case_id=case_id,
            question=asked,
            outcome=checked.outcome,
            answer=checked.answer,
            sources=checked.sources,
            created_at=self._clock(),
            plan_ids=checked.plan_ids,
            plan_sources=checked.plan_sources,
            advice=checked.advice,
        )
        self._messages.add(message)
        logger.info(
            "Question answered",
            extra={
                CONTEXT_KEY: {"outcome": checked.outcome.value, "sources": len(checked.sources)}
            },
        )
        return message

    # ------------------------------------------------------------ input

    def _case(self, case_id: uuid.UUID) -> Case:
        case = self._cases.get(case_id)
        if case is None:
            msg = "Case not found"
            raise NotFoundError(msg)
        return case

    def _answer(
        self,
        case: Case,
        report: AnalysisReport,
        question: str,
        earlier: Sequence[ChatMessage],
    ) -> CheckedAnswer:
        evidence = case_items(case, report)
        about = (case.treatment, report.insurer_reason, earlier[-1].question if earlier else None)
        clauses = policy_items(self._clauses(case.policy_id, question, about))
        concerns_plans = self._plans.concerns_plans(question, earlier)
        plans = (
            self._plans.collect(question, None, earlier, beside_claim=True)
            if concerns_plans
            else None
        )
        plan_items = () if plans is None else plans.items
        return with_plan_links(
            self._answerer.answer(
                PromptName.ANSWER_QUESTION,
                {
                    "case_data": labelled_text(evidence),
                    "policy_clauses": labelled_text(clauses) or NOTHING,
                    "plans": labelled_text(plan_items) or NOTHING,
                    "conversation": conversation_text(earlier),
                    "question": question,
                },
                (*evidence, *clauses, *plan_items),
                CASE_KINDS,
                NO_ASKED_PLANS if plans is None else plans.asked_plans,
            ),
            plans,
        )

    def _clauses(
        self, policy_id: str | None, question: str, about: Iterable[str | None]
    ) -> list[PolicyChunk]:
        """Clauses of this case's policy only. The second search adds what the case and the
        conversation are ``about``, so "why?" or "is that correct?" still finds its clause."""
        if policy_id is None:
            return []
        in_context = QUERY_SEPARATOR.join(part for part in (*about, question) if part)
        found: dict[str, PolicyChunk] = {}
        for query in dict.fromkeys((question, in_context)):
            for chunk in self._retrieval.search(policy_id, query):
                found.setdefault(chunk.chunk_id, chunk)
        return list(found.values())
