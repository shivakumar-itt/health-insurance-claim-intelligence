"""Request and response bodies of the chat: about an analysed case, or about plans."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime

from app.api.schemas.base import ApiModel
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome
from app.domain.plan_needs import PersonKind
from app.domain.plan_suggestions import CheckResult, PlanAdvice, SuggestionRule
from app.services.report import SourceOut, source_out


class AskQuestionRequest(ApiModel):
    question: str  # its length limit is a setting, checked by ChatService


class AskPlanQuestionRequest(AskQuestionRequest):
    plan_id: str | None = None  # the plan open on the page, if any


class PlanSourceOut(ApiModel):
    plan_id: str
    plan: str
    insurer: str
    document: str
    url: str
    page: int | None


class PersonOut(ApiModel):
    kind: PersonKind
    age: int | None


class PlanPriceOut(ApiModel):
    area: str
    amount: int
    gst_included: bool | None
    source: PlanSourceOut


class SuggestionCheckOut(ApiModel):
    rule: SuggestionRule
    result: CheckResult
    label: str | None
    words: str | None
    source: PlanSourceOut | None


class SuggestedPlanOut(ApiModel):
    plan_id: str
    plan: str
    insurer: str
    cover: int | None
    prices: list[PlanPriceOut]
    checks: list[SuggestionCheckOut]


class PlanAdviceOut(ApiModel):
    """The next question, or the plans that fit and what they were chosen for."""

    question: str | None
    people: list[PersonOut]
    cover: int | None
    budget: int | None
    illness: bool | None
    plans: list[SuggestedPlanOut]
    fitting: int
    ruled_out_by: SuggestionRule | None


class ChatMessageOut(ApiModel):
    id: uuid.UUID
    question: str
    outcome: ChatOutcome
    answer: str | None
    sources: list[SourceOut]
    plan_sources: list[PlanSourceOut]
    advice: PlanAdviceOut | None
    created_at: datetime


class ChatHistoryOut(ApiModel):
    messages: list[ChatMessageOut]
    question_max_chars: int


def chat_message_out(message: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(
        id=message.id,
        question=message.question,
        outcome=message.outcome,
        answer=message.answer,
        sources=[source_out(source) for source in message.sources],
        plan_sources=[PlanSourceOut(**asdict(source)) for source in message.plan_sources],
        advice=None if message.advice is None else _advice_out(message.advice),
        created_at=message.created_at,
    )


def _advice_out(advice: PlanAdvice) -> PlanAdviceOut:
    needs = advice.needs
    return PlanAdviceOut(
        question=advice.question,
        people=[PersonOut(kind=person.kind, age=person.age) for person in needs.people],
        cover=needs.cover,
        budget=needs.budget,
        illness=needs.illness,
        plans=[SuggestedPlanOut.model_validate(asdict(plan)) for plan in advice.plans],
        fitting=advice.fitting,
        ruled_out_by=advice.ruled_out_by,
    )
