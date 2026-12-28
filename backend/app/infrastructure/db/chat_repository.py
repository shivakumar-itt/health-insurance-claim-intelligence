"""PostgreSQL ``ChatRepository``: questions about a case, and conversations outside any case."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome, DocumentType, SourceKind
from app.domain.plan_suggestions import PlanAdvice
from app.domain.plans import PlanSourceRef
from app.domain.value_objects import SourceRef
from app.infrastructure.db.models import ChatConversationRecord, ChatMessageRecord
from app.infrastructure.db.repositories import source_json
from app.infrastructure.db.session import transaction

_ADVICE: Final = TypeAdapter(PlanAdvice)


class SqlChatRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def add(self, message: ChatMessage) -> None:
        record = ChatMessageRecord(
            id=message.id,
            case_id=message.case_id,
            conversation_id=message.conversation_id,
            question=message.question,
            outcome=message.outcome.value,
            answer=message.answer,
            sources=[source_json(source) for source in message.sources],
            plan_ids=list(message.plan_ids),
            plan_sources=[asdict(source) for source in message.plan_sources],
            advice=(
                None if message.advice is None else _ADVICE.dump_python(message.advice, mode="json")
            ),
            created_at=message.created_at,
        )
        try:
            with transaction(self._session_factory) as session:
                if message.conversation_id is not None:
                    _touch(session, message.conversation_id, message.created_at)
                session.add(record)
        except IntegrityError as exc:  # the case was deleted while the answer was written
            msg = "Case not found"
            raise NotFoundError(msg) from exc

    def list_latest(self, case_id: uuid.UUID, limit: int) -> list[ChatMessage]:
        return self._latest(
            select(ChatMessageRecord).where(ChatMessageRecord.case_id == case_id), limit
        )

    def list_conversation(
        self, conversation_id: uuid.UUID, limit: int, used_since: datetime
    ) -> list[ChatMessage]:
        statement = (
            select(ChatMessageRecord)
            .join(
                ChatConversationRecord,
                ChatConversationRecord.id == ChatMessageRecord.conversation_id,
            )
            .where(
                ChatConversationRecord.id == conversation_id,
                ChatConversationRecord.last_used_at >= used_since,
            )
        )
        return self._latest(statement, limit)

    def delete_conversation(self, conversation_id: uuid.UUID) -> None:
        with transaction(self._session_factory) as session:
            session.execute(
                delete(ChatConversationRecord).where(ChatConversationRecord.id == conversation_id)
            )

    def delete_conversations_unused_since(self, when: datetime) -> int:
        with transaction(self._session_factory) as session:
            deleted = session.scalars(
                delete(ChatConversationRecord)
                .where(ChatConversationRecord.last_used_at < when)
                .returning(ChatConversationRecord.id)
            )
            return len(deleted.all())

    def _latest(self, statement: Select[ChatMessageRecord], limit: int) -> list[ChatMessage]:
        newest_first = statement.order_by(
            ChatMessageRecord.created_at.desc(), ChatMessageRecord.id
        ).limit(limit)
        with transaction(self._session_factory) as session:
            latest = [_to_message(record) for record in session.scalars(newest_first)]
        return latest[::-1]


def _touch(session: Session, conversation_id: uuid.UUID, when: datetime) -> None:
    """Create the conversation, or note that it was used again."""
    session.execute(
        insert(ChatConversationRecord)
        .values(id=conversation_id, created_at=when, last_used_at=when)
        .on_conflict_do_update(index_elements=["id"], set_={"last_used_at": when})
    )


def _to_message(record: ChatMessageRecord) -> ChatMessage:
    return ChatMessage(
        id=record.id,
        case_id=record.case_id,
        question=record.question,
        outcome=ChatOutcome(record.outcome),
        answer=record.answer,
        sources=tuple(_to_source(source) for source in record.sources),
        created_at=record.created_at,
        conversation_id=record.conversation_id,
        plan_ids=tuple(record.plan_ids),
        plan_sources=tuple(PlanSourceRef(**source) for source in record.plan_sources),
        advice=None if record.advice is None else _ADVICE.validate_python(record.advice),
    )


def _to_source(stored: dict[str, Any]) -> SourceRef:
    return SourceRef(
        kind=SourceKind(stored["kind"]),
        document_type=DocumentType(stored["document_type"]),
        page=stored["page"],
        document_id=stored["document_id"],
        section=stored["section"],
    )
