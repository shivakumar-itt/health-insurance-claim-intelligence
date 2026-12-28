"""SQLAlchemy ORM models (persistence shape only; no business logic).

Status, stage and type columns are stored as short strings. The repositories
(Phase 3) convert them to and from the domain ``Enum`` classes, so the database
schema does not change every time an enum gains a member.

Deleting a case cascades to every row created for it (documents, extracted
fields, findings, audit entries), which supports the delete-case requirement.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Final

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

CODE_LENGTH: Final = 64  # enum values, rule IDs, field names
NAME_LENGTH: Final = 255  # file names, rule names, sections
CONTENT_HASH_LENGTH: Final = 64  # hex SHA-256
STORAGE_KEY_LENGTH: Final = 512

CASCADE: Final = "CASCADE"
SET_NULL: Final = "SET NULL"

NAMING_CONVENTION: Final = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

JsonDict = dict[str, Any]
JsonList = list[Any]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {  # noqa: RUF012 - SQLAlchemy reads this class attribute
        JsonDict: JSON().with_variant(JSONB(), "postgresql"),
        JsonList: JSON().with_variant(JSONB(), "postgresql"),
    }


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _case_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("cases.id", ondelete=CASCADE), index=True, nullable=False)


class CaseRecord(Base):
    __tablename__ = "cases"

    id: Mapped[uuid.UUID] = _uuid_pk()
    stage: Mapped[str] = mapped_column(String(CODE_LENGTH))
    status: Mapped[str] = mapped_column(String(CODE_LENGTH))
    treatment: Mapped[str | None] = mapped_column(Text)
    treatment_date: Mapped[date | None] = mapped_column(Date)
    policy_id: Mapped[str | None] = mapped_column(String(CONTENT_HASH_LENGTH), index=True)
    details: Mapped[JsonDict | None]
    result: Mapped[str | None] = mapped_column(String(CODE_LENGTH))
    report: Mapped[JsonDict | None]
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    documents: Mapped[list[DocumentRecord]] = relationship(
        back_populates="case", cascade="all, delete-orphan", passive_deletes=True
    )


class DocumentRecord(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    case_id: Mapped[uuid.UUID] = _case_fk()
    doc_type: Mapped[str] = mapped_column(String(CODE_LENGTH))
    file_name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    storage_key: Mapped[str] = mapped_column(String(STORAGE_KEY_LENGTH))
    content_hash: Mapped[str] = mapped_column(String(CONTENT_HASH_LENGTH), index=True)
    policy_id: Mapped[str | None] = mapped_column(String(CONTENT_HASH_LENGTH), index=True)
    page_count: Mapped[int | None] = mapped_column(Integer)
    is_indexed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _created_at()

    case: Mapped[CaseRecord] = relationship(back_populates="documents")


class ExtractedFieldRecord(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[uuid.UUID] = _uuid_pk()
    case_id: Mapped[uuid.UUID] = _case_fk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete=CASCADE), index=True, nullable=False
    )
    field_name: Mapped[str] = mapped_column(String(CODE_LENGTH))
    value: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()


class RuleRecord(Base):
    """Mirror of rule metadata loaded from ``config/rules/*.yaml`` (for audit and display)."""

    __tablename__ = "rules"

    id: Mapped[str] = mapped_column(String(CODE_LENGTH), primary_key=True)
    rule_group: Mapped[str] = mapped_column(String(CODE_LENGTH))
    name: Mapped[str] = mapped_column(String(NAME_LENGTH))
    value: Mapped[JsonDict]
    source: Mapped[str] = mapped_column(Text)
    effective_date: Mapped[date | None] = mapped_column(Date)
    verified: Mapped[bool] = mapped_column(Boolean)
    rules_version: Mapped[str] = mapped_column(String(CODE_LENGTH))
    loaded_at: Mapped[datetime] = _created_at()


class FindingRecord(Base):
    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = _uuid_pk()
    case_id: Mapped[uuid.UUID] = _case_fk()
    finding_type: Mapped[str] = mapped_column(String(CODE_LENGTH))
    status: Mapped[str] = mapped_column(String(CODE_LENGTH))
    source_kind: Mapped[str | None] = mapped_column(String(CODE_LENGTH))
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete=SET_NULL), index=True
    )
    source_page: Mapped[int | None] = mapped_column(Integer)
    source_section: Mapped[str | None] = mapped_column(String(NAME_LENGTH))
    explanation: Mapped[str] = mapped_column(Text)
    details: Mapped[JsonDict | None]
    created_at: Mapped[datetime] = _created_at()


class ChatConversationRecord(Base):
    """A conversation outside any case. Its id is a random code known only to the visitor."""

    __tablename__ = "chat_conversations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = _created_at()
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ChatMessageRecord(Base):
    """One question and its answer (``answer`` is empty unless it was answered). It belongs to one
    case or to one conversation."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint("num_nonnulls(case_id, conversation_id) = 1", name="one_owner"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cases.id", ondelete=CASCADE), index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chat_conversations.id", ondelete=CASCADE), index=True
    )
    question: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(CODE_LENGTH))
    answer: Mapped[str | None] = mapped_column(Text)
    sources: Mapped[JsonList]
    plan_ids: Mapped[JsonList] = mapped_column(server_default="[]")
    plan_sources: Mapped[JsonList] = mapped_column(server_default="[]")
    advice: Mapped[JsonDict | None]
    created_at: Mapped[datetime] = _created_at()


class PlanVersionRecord(Base):
    """What was read from an insurer's documents about one plan (no personal data)."""

    __tablename__ = "plan_versions"
    __table_args__ = (
        Index(
            "uq_plan_versions_one_draft",
            "plan_id",
            unique=True,
            postgresql_where=text("status = 'DRAFT'"),
        ),
        Index(
            "uq_plan_versions_one_approved",
            "plan_id",
            unique=True,
            postgresql_where=text("status = 'APPROVED'"),
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    plan_id: Mapped[str] = mapped_column(String(CODE_LENGTH), index=True)
    status: Mapped[str] = mapped_column(String(CODE_LENGTH))
    settings_version: Mapped[str] = mapped_column(String(NAME_LENGTH))
    content: Mapped[JsonDict]
    created_at: Mapped[datetime] = _created_at()
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLogRecord(Base):
    """Actions, inputs used, rules applied and result: identifiers only, no personal data."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = _uuid_pk()
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cases.id", ondelete=CASCADE), index=True
    )
    action: Mapped[str] = mapped_column(String(CODE_LENGTH))
    inputs: Mapped[JsonDict | None]
    rules_applied: Mapped[JsonList | None]
    result: Mapped[str | None] = mapped_column(String(CODE_LENGTH))
    created_at: Mapped[datetime] = _created_at()
