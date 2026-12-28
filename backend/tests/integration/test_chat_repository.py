"""SqlChatRepository against a throw-away, migrated PostgreSQL database."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError
from app.domain.entities import Case, ChatMessage
from app.domain.enums import CaseStage, CaseStatus, ChatOutcome, DocumentType
from app.domain.plan_needs import Person, PersonKind, PlanNeeds
from app.domain.plan_suggestions import (
    CheckResult,
    PlanAdvice,
    PlanPrice,
    SuggestedPlan,
    SuggestionCheck,
    SuggestionRule,
)
from app.domain.plans import PlanSourceRef
from app.domain.value_objects import SourceRef
from app.infrastructure.db.chat_repository import SqlChatRepository
from app.infrastructure.db.models import ChatMessageRecord
from app.infrastructure.db.repositories import SqlCaseRepository
from tests.integration.db_helpers import run_alembic

pytestmark = pytest.mark.integration

CREATED = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
SOURCES = (
    SourceRef.policy_page(2, "2.2 Waiting periods"),
    SourceRef.document_page(DocumentType.HOSPITAL_BILL, 1, str(uuid.uuid4())),
)


@pytest.fixture
def sessions(scratch_engine: Engine) -> sessionmaker[Session]:
    run_alembic(scratch_engine, "upgrade")
    return sessionmaker(bind=scratch_engine, expire_on_commit=False)


def _stored_case(sessions: sessionmaker[Session]) -> Case:
    case = Case(uuid.uuid4(), CaseStage.PRE_CLAIM, CaseStatus.CREATED, CREATED)
    SqlCaseRepository(sessions).add(case)
    return case


def _message(
    case_id: uuid.UUID, minute: int = 0, answer: str | None = "It is over."
) -> ChatMessage:
    return ChatMessage(
        id=uuid.uuid4(),
        case_id=case_id,
        question=f"Synthetic question {minute}?",
        outcome=ChatOutcome.ANSWERED if answer else ChatOutcome.ADVICE,
        answer=answer,
        sources=SOURCES if answer else (),
        created_at=CREATED + timedelta(minutes=minute),
    )


def test_messages_round_trip_latest_kept_oldest_first(sessions: sessionmaker[Session]) -> None:
    repository = SqlChatRepository(sessions)
    case, other = _stored_case(sessions), _stored_case(sessions)
    messages = [_message(case.id, 0), _message(case.id, 1, answer=None), _message(case.id, 2)]
    for message in (messages[2], messages[0], messages[1], _message(other.id)):
        repository.add(message)
    assert repository.list_latest(case.id, limit=10) == messages
    assert repository.list_latest(case.id, limit=2) == messages[1:]


def test_messages_go_with_their_case(sessions: sessionmaker[Session]) -> None:
    repository = SqlChatRepository(sessions)
    case = _stored_case(sessions)
    repository.add(_message(case.id))
    assert SqlCaseRepository(sessions).delete(case.id)
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ChatMessageRecord)) == 0
    with pytest.raises(NotFoundError):  # deleted while the answer was being written
        repository.add(_message(case.id))


# ---------------------------------------------------------------- conversations outside a case

LONG_AGO = CREATED - timedelta(days=30)
PLAN_SOURCE = PlanSourceRef("care", "Care", "Insurer", "Sheet", "https://insurer.example/a.pdf", 3)


def _plan_message(conversation_id: uuid.UUID, minute: int = 0) -> ChatMessage:
    return ChatMessage(
        id=uuid.uuid4(),
        case_id=None,
        conversation_id=conversation_id,
        question="Synthetic question?",
        outcome=ChatOutcome.ANSWERED,
        answer="Care has it.",
        sources=(),
        created_at=CREATED + timedelta(minutes=minute),
        plan_ids=("care",),
        plan_sources=(PLAN_SOURCE,),
    )


def test_conversations_round_trip_and_can_be_deleted(sessions: sessionmaker[Session]) -> None:
    repository = SqlChatRepository(sessions)
    first, second = uuid.uuid4(), uuid.uuid4()
    messages = [_plan_message(first, minute) for minute in range(3)]
    for message in (*messages, _plan_message(second)):
        repository.add(message)
    assert repository.list_conversation(first, 10, LONG_AGO) == messages
    assert repository.list_conversation(first, 2, LONG_AGO) == messages[1:]
    assert repository.list_conversation(uuid.uuid4(), 10, LONG_AGO) == []
    repository.delete_conversation(first)
    repository.delete_conversation(first)  # already gone: nothing to do
    assert repository.list_conversation(first, 10, LONG_AGO) == []
    assert len(repository.list_conversation(second, 10, LONG_AGO)) == 1


def test_only_unused_conversations_expire(sessions: sessionmaker[Session]) -> None:
    repository = SqlChatRepository(sessions)
    case = _stored_case(sessions)
    repository.add(_message(case.id))
    unused, used = uuid.uuid4(), uuid.uuid4()
    for message in (_plan_message(unused), _plan_message(used), _plan_message(used, minute=10)):
        repository.add(message)
    limit = CREATED + timedelta(minutes=5)
    assert repository.list_conversation(unused, 10, limit) == []
    assert repository.delete_conversations_unused_since(limit) == 1
    assert repository.list_conversation(unused, 10, LONG_AGO) == []
    assert len(repository.list_conversation(used, 10, limit)) == 2
    assert len(repository.list_latest(case.id, 10)) == 1


def test_a_message_has_exactly_one_owner(sessions: sessionmaker[Session]) -> None:
    with pytest.raises(IntegrityError), sessions.begin() as session:
        session.add(ChatMessageRecord(question="?", outcome="ADVICE", sources=[]))


def test_suggested_plans_round_trip(sessions: sessionmaker[Session]) -> None:
    repository = SqlChatRepository(sessions)
    conversation = uuid.uuid4()
    check = SuggestionCheck(
        SuggestionRule.PREFERENCE, CheckResult.WATCH, "Maternity cover", "Not covered", PLAN_SOURCE
    )
    plan = SuggestedPlan(
        "care", "Care", "Insurer", 500_000, (PlanPrice("All", 9_000, False, PLAN_SOURCE),), (check,)
    )
    advice = PlanAdvice(
        PlanNeeds((Person(PersonKind.ADULT, 34), Person(PersonKind.CHILD)), 500_000, 10_000, False),
        asked=("PEOPLE",),
        plans=(plan,),
        fitting=4,
    )
    message = replace(
        _plan_message(conversation), outcome=ChatOutcome.SUGGESTED, answer=None, advice=advice
    )
    repository.add(message)
    assert repository.list_conversation(conversation, 10, LONG_AGO) == [message]
