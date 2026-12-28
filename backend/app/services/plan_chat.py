"""Questions about the plans on the website, asked outside any claim.

A conversation is known only by a random code kept in the visitor's browser. It holds no claim
data. Visitors can delete it, and conversations not used for long are deleted.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Final

from app.core.logging import CONTEXT_KEY
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from app.domain.ports import ChatRepository
from app.services.case_workflow import Clock
from app.services.chat_answering import (
    ChatAnswerer,
    ChatLimits,
    CheckedAnswer,
    conversation_text,
    valid_question,
)
from app.services.chat_context import labelled_text
from app.services.plan_advice import PlanAdvisor
from app.services.plan_evidence import PlanEvidence, PlanEvidenceService

logger = logging.getLogger(__name__)

PLAN_KINDS: Final = frozenset(
    {
        ChatOutcome.ANSWERED,
        ChatOutcome.NOT_IN_PLANS,
        ChatOutcome.PLAN_CHOICE,
        ChatOutcome.NEEDS_CLAIM,
        ChatOutcome.ADVICE,
        ChatOutcome.SMALL_TALK,
        ChatOutcome.EXPLAINED,
        ChatOutcome.OFF_TOPIC,
        ChatOutcome.UNCLEAR,
        ChatOutcome.UNSAFE,
        ChatOutcome.URGENT,
    }
)


class PlanChatService:
    def __init__(
        self,
        *,
        messages: ChatRepository,
        evidence: PlanEvidenceService,
        answerer: ChatAnswerer,
        advisor: PlanAdvisor,
        limits: ChatLimits,
        keep_unused: timedelta,
        clock: Clock,
    ) -> None:
        self._messages = messages
        self._evidence = evidence
        self._answerer = answerer
        self._advisor = advisor
        self._limits = limits
        self._keep_unused = keep_unused
        self._clock = clock

    @property
    def question_max_chars(self) -> int:
        return self._limits.question_max_chars

    def history(self, conversation_id: uuid.UUID) -> list[ChatMessage]:
        """The latest messages, oldest first; none for a new or expired conversation."""
        return self._latest(conversation_id, self._limits.list_limit)

    def ask(
        self, conversation_id: uuid.UUID, question: str, open_plan: str | None = None
    ) -> ChatMessage:
        """Answer and store one question. Nothing is stored if the language model fails."""
        asked = valid_question(question, self._limits)
        self._messages.delete_conversations_unused_since(self._clock() - self._keep_unused)
        earlier = self._latest(conversation_id, self._limits.remembered_messages)
        checked = self._advisor.reply(
            asked, earlier, lambda: self._answer(asked, open_plan, self._limits.context(earlier))
        )
        message = ChatMessage(
            id=uuid.uuid4(),
            case_id=None,
            conversation_id=conversation_id,
            question=asked,
            outcome=checked.outcome,
            answer=checked.answer,
            sources=(),
            created_at=self._clock(),
            plan_ids=checked.plan_ids,
            plan_sources=checked.plan_sources,
            advice=checked.advice,
        )
        self._messages.add(message)
        logger.info(
            "Plan question answered",
            extra={
                CONTEXT_KEY: {
                    "outcome": checked.outcome.value,
                    "plans": len(message.plan_ids),
                    "sources": len(checked.plan_sources),
                }
            },
        )
        return message

    def clear(self, conversation_id: uuid.UUID) -> None:
        self._messages.delete_conversation(conversation_id)

    def _latest(self, conversation_id: uuid.UUID, limit: int) -> list[ChatMessage]:
        used_since = self._clock() - self._keep_unused
        return self._messages.list_conversation(conversation_id, limit, used_since)

    def _answer(
        self, question: str, open_plan: str | None, earlier: Sequence[ChatMessage]
    ) -> CheckedAnswer:
        evidence = self._evidence.collect(question, open_plan, earlier)
        if evidence is None:
            return CheckedAnswer(ChatOutcome.NO_PLANS)
        items = (evidence.overview, *evidence.items)
        checked = self._answerer.answer(
            PromptName.ANSWER_PLAN_QUESTION,
            {
                "plans": labelled_text(items),
                "conversation": conversation_text(earlier),
                "question": question,
            },
            items,
            PLAN_KINDS,
            evidence.asked_plans,
        )
        linked = with_plan_links(checked, evidence)
        return replace(linked, plan_ids=linked.plan_ids or evidence.about)


def with_plan_links(checked: CheckedAnswer, evidence: PlanEvidence | None) -> CheckedAnswer:
    """When the documents do not answer the question, link to them."""
    if checked.outcome is not ChatOutcome.NOT_IN_PLANS or evidence is None:
        return checked
    return replace(checked, plan_sources=evidence.links, plan_ids=evidence.about)
