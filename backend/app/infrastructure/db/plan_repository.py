"""PostgreSQL ``PlanRepository``. A version's content is stored whole: it never changes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Final

from pydantic import TypeAdapter
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import NotFoundError
from app.domain.plans import PlanContent, PlanVersion, PlanVersionStatus
from app.infrastructure.db.models import PlanVersionRecord
from app.infrastructure.db.session import transaction

_CONTENT: Final[TypeAdapter[PlanContent]] = TypeAdapter(PlanContent)


class SqlPlanRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self, plan_id: str, status: PlanVersionStatus) -> PlanVersion | None:
        statement = (
            select(PlanVersionRecord)
            .where(PlanVersionRecord.plan_id == plan_id, PlanVersionRecord.status == status.value)
            .order_by(PlanVersionRecord.approved_at.desc(), PlanVersionRecord.id)
            .limit(1)
        )
        with transaction(self._session_factory) as session:
            record = session.scalar(statement)
            return None if record is None else _to_version(record)

    def list_approved(self) -> list[PlanVersion]:
        approved = PlanVersionRecord.status == PlanVersionStatus.APPROVED.value
        with transaction(self._session_factory) as session:
            records = session.scalars(select(PlanVersionRecord).where(approved))
            return [_to_version(record) for record in records]

    def save_draft(self, version: PlanVersion) -> None:
        with transaction(self._session_factory) as session:
            session.execute(
                delete(PlanVersionRecord).where(
                    PlanVersionRecord.plan_id == version.plan_id,
                    PlanVersionRecord.status == PlanVersionStatus.DRAFT.value,
                )
            )
            session.add(
                PlanVersionRecord(
                    id=version.id,
                    plan_id=version.plan_id,
                    status=PlanVersionStatus.DRAFT.value,
                    settings_version=version.settings_version,
                    content=_content_json(version.content),
                    created_at=version.created_at,
                    checked_at=version.checked_at,
                )
            )

    def mark_checked(self, version_id: uuid.UUID, when: datetime) -> None:
        with transaction(self._session_factory) as session:
            session.execute(
                update(PlanVersionRecord)
                .where(PlanVersionRecord.id == version_id)
                .values(checked_at=when)
            )

    def publish(self, version_id: uuid.UUID, when: datetime) -> None:
        with transaction(self._session_factory) as session:
            record = session.get(PlanVersionRecord, version_id, with_for_update=True)
            if record is None:
                msg = "Plan version not found"
                raise NotFoundError(msg)
            session.execute(
                update(PlanVersionRecord)
                .where(
                    PlanVersionRecord.plan_id == record.plan_id,
                    PlanVersionRecord.status == PlanVersionStatus.APPROVED.value,
                )
                .values(status=PlanVersionStatus.REPLACED.value)
            )
            record.status = PlanVersionStatus.APPROVED.value
            record.approved_at = when


def _content_json(content: PlanContent) -> dict[str, Any]:
    dumped: dict[str, Any] = _CONTENT.dump_python(content, mode="json")
    return dumped


def _to_version(record: PlanVersionRecord) -> PlanVersion:
    return PlanVersion(
        id=record.id,
        plan_id=record.plan_id,
        status=PlanVersionStatus(record.status),
        settings_version=record.settings_version,
        content=_CONTENT.validate_python(record.content),
        created_at=record.created_at,
        checked_at=record.checked_at,
        approved_at=record.approved_at,
    )
