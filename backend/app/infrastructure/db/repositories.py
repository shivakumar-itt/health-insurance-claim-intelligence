"""PostgreSQL ``CaseRepository`` (SQLAlchemy 2.x). Maps the ``Case`` aggregate to ORM records.

Enum values are stored as their string values and converted back here, at the boundary. Each
method runs in its own transaction; database outages become ``ExternalServiceError`` and duplicate
ids become ``ConflictError``. Nothing here logs case contents.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from contextlib import AbstractContextManager
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, sessionmaker

from app.core.errors import ConflictError, NotFoundError
from app.domain.entities import (
    RESULT_TYPE_BY_STAGE,
    Case,
    CaseDocument,
    ExtractedField,
    FieldValue,
    Finding,
)
from app.domain.enums import CaseStage, CaseStatus, DocumentType
from app.domain.ports import AuditEntry, ExplainedFinding, StoredPolicy
from app.domain.value_objects import Money, SourceRef
from app.infrastructure.db.models import (
    AuditLogRecord,
    CaseRecord,
    DocumentRecord,
    ExtractedFieldRecord,
    FindingRecord,
    JsonDict,
)
from app.infrastructure.db.session import transaction


class SqlCaseRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def _transaction(self) -> AbstractContextManager[Session]:
        return transaction(self._session_factory)

    # ------------------------------------------------------------ port

    def add(self, case: Case) -> None:
        try:
            with self._transaction() as session:
                record = CaseRecord(id=case.id, created_at=case.created_at)
                _copy_to_record(case, record)
                record.documents = [_document_record(case.id, doc) for doc in case.documents]
                session.add(record)
        except IntegrityError as exc:
            msg = "A case or document with this id already exists"
            raise ConflictError(msg) from exc

    def get(self, case_id: uuid.UUID) -> Case | None:
        with self._transaction() as session:
            record = session.get(CaseRecord, case_id, options=[selectinload(CaseRecord.documents)])
            return None if record is None else _to_case(record)

    def list_recent(self, limit: int) -> list[Case]:
        statement = (
            select(CaseRecord)
            .options(selectinload(CaseRecord.documents))
            .order_by(CaseRecord.created_at.desc(), CaseRecord.id)
            .limit(limit)
        )
        with self._transaction() as session:
            return [_to_case(record) for record in session.scalars(statement)]

    def update(self, case: Case) -> None:
        try:
            with self._transaction() as session:
                record = session.get(
                    CaseRecord, case.id, options=[selectinload(CaseRecord.documents)]
                )
                if record is None:
                    msg = "Case not found"
                    raise NotFoundError(msg)
                _copy_to_record(case, record)
                _sync_documents(record, case)
        except IntegrityError as exc:
            msg = "A document with this id already exists"
            raise ConflictError(msg) from exc

    def delete(self, case_id: uuid.UUID) -> bool:
        with self._transaction() as session:
            record = session.get(CaseRecord, case_id)
            if record is None:
                return False
            session.delete(record)
            return True

    def count_cases_with_policy(self, policy_id: str) -> int:
        statement = (
            select(func.count()).select_from(CaseRecord).where(CaseRecord.policy_id == policy_id)
        )
        with self._transaction() as session:
            return int(session.scalar(statement) or 0)

    def list_policies(self, limit: int) -> list[StoredPolicy]:
        # One row per policy: its most recent upload (name and pages as last uploaded).
        ranked = (
            select(
                DocumentRecord.policy_id,
                DocumentRecord.file_name,
                DocumentRecord.page_count,
                DocumentRecord.created_at,
                func.row_number()
                .over(
                    partition_by=DocumentRecord.policy_id,
                    order_by=(DocumentRecord.created_at.desc(), DocumentRecord.id),
                )
                .label("recency"),
            )
            .where(DocumentRecord.policy_id.is_not(None))
            .subquery()
        )
        statement = (
            select(ranked.c.policy_id, ranked.c.file_name, ranked.c.page_count, ranked.c.created_at)
            .where(ranked.c.recency == 1)
            .order_by(ranked.c.created_at.desc(), ranked.c.policy_id)
            .limit(limit)
        )
        with self._transaction() as session:
            return [
                StoredPolicy(str(row.policy_id), row.file_name, row.page_count, row.created_at)
                for row in session.execute(statement)
            ]

    def save_analysis(
        self,
        case: Case,
        findings: Sequence[ExplainedFinding],
        fields: Sequence[ExtractedField],
    ) -> None:
        document_ids = {document.id for document in case.documents}
        with self._transaction() as session:
            record = session.get(CaseRecord, case.id, options=[selectinload(CaseRecord.documents)])
            if record is None:
                msg = "Case not found"
                raise NotFoundError(msg)
            _copy_to_record(case, record)
            _sync_documents(record, case)
            session.flush()  # documents first: findings and fields reference them
            session.execute(delete(FindingRecord).where(FindingRecord.case_id == case.id))
            session.execute(
                delete(ExtractedFieldRecord).where(ExtractedFieldRecord.case_id == case.id)
            )
            session.add_all(_finding_record(case.id, item, document_ids) for item in findings)
            session.add_all(
                _field_record(case.id, item, document_id)
                for item in fields
                if (document_id := _document_id(item.source, document_ids)) is not None
            )

    def record_audit(self, entry: AuditEntry) -> None:
        with self._transaction() as session:
            session.add(
                AuditLogRecord(
                    case_id=entry.case_id,
                    action=entry.action.value,
                    inputs=None if entry.inputs is None else dict(entry.inputs),
                    rules_applied=list(entry.rules_applied),
                    result=entry.result,
                )
            )


# ---------------------------------------------------------------- mapping


def _copy_to_record(case: Case, record: CaseRecord) -> None:
    record.stage = case.stage.value
    record.status = case.status.value
    record.policy_id = case.policy_id
    record.treatment = case.treatment
    record.treatment_date = case.treatment_date
    record.details = None if case.details is None else dict(case.details)
    record.result = None if case.result is None else case.result.value
    record.report = None if case.report is None else dict(case.report)


def _document_record(case_id: uuid.UUID, document: CaseDocument) -> DocumentRecord:
    record = DocumentRecord(id=document.id, case_id=case_id)
    _copy_document(document, record)
    return record


def _copy_document(document: CaseDocument, record: DocumentRecord) -> None:
    record.doc_type = document.doc_type.value
    record.file_name = document.file_name
    record.storage_key = document.storage_key
    record.content_hash = document.content_hash
    record.page_count = document.page_count
    record.policy_id = document.policy_id
    record.is_indexed = document.is_indexed


def _sync_documents(record: CaseRecord, case: Case) -> None:
    """Make the stored documents equal the aggregate's: update, add, and remove."""
    wanted = {document.id: document for document in case.documents}
    for existing in list(record.documents):
        if existing.id in wanted:
            _copy_document(wanted.pop(existing.id), existing)
        else:
            record.documents.remove(existing)
    record.documents.extend(_document_record(case.id, doc) for doc in wanted.values())


def _to_case(record: CaseRecord) -> Case:
    stage = CaseStage(record.stage)
    return Case(
        id=record.id,
        stage=stage,
        status=CaseStatus(record.status),
        created_at=record.created_at,
        policy_id=record.policy_id,
        treatment=record.treatment,
        treatment_date=record.treatment_date,
        documents=tuple(
            _to_document(document)
            for document in sorted(record.documents, key=lambda d: (d.created_at, d.id))
        ),
        details=record.details,
        result=None if record.result is None else RESULT_TYPE_BY_STAGE[stage](record.result),
        report=record.report,
    )


def _to_document(record: DocumentRecord) -> CaseDocument:
    return CaseDocument(
        id=record.id,
        doc_type=DocumentType(record.doc_type),
        file_name=record.file_name,
        storage_key=record.storage_key,
        content_hash=record.content_hash,
        page_count=record.page_count,
        policy_id=record.policy_id,
        is_indexed=record.is_indexed,
    )


def _document_id(source: SourceRef, known: set[uuid.UUID]) -> uuid.UUID | None:
    if source.document_id is None:
        return None
    try:
        document_id = uuid.UUID(source.document_id)
    except ValueError:
        return None
    return document_id if document_id in known else None


def _json_value(value: object) -> object:
    if isinstance(value, date | Decimal | uuid.UUID):
        return str(value)
    return value


def source_json(source: SourceRef) -> JsonDict:
    return {
        "kind": source.kind.value,
        "document_type": source.document_type.value,
        "page": source.page,
        "document_id": source.document_id,
        "section": source.section,
    }


def _finding_record(
    case_id: uuid.UUID, item: ExplainedFinding, document_ids: set[uuid.UUID]
) -> FindingRecord:
    finding: Finding = item.finding
    primary = finding.sources[0] if finding.sources else None
    return FindingRecord(
        case_id=case_id,
        finding_type=finding.finding_type.value,
        status=finding.outcome.value,
        source_kind=None if primary is None else primary.kind.value,
        source_document_id=None if primary is None else _document_id(primary, document_ids),
        source_page=None if primary is None else primary.page,
        source_section=None if primary is None else primary.section,
        explanation=item.explanation or "",
        details={
            "reason": finding.reason.value,
            "sources": [source_json(source) for source in finding.sources],
            "rules_applied": [
                {"rule_id": rule.rule_id.value, "status": rule.status.value}
                for rule in finding.rules_applied
            ],
            "deduction": None if finding.deduction is None else str(finding.deduction.amount),
            "requires_confirmation": finding.requires_confirmation,
            "details": {key: _json_value(value) for key, value in finding.details.items()},
        },
    )


def _field_text(value: FieldValue | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, Money):
        return str(value.amount)
    return str(value)


def _field_record(
    case_id: uuid.UUID, item: ExtractedField, document_id: uuid.UUID
) -> ExtractedFieldRecord:
    return ExtractedFieldRecord(
        case_id=case_id,
        document_id=document_id,
        field_name=item.field.value,
        value=_field_text(item.value),
        page=item.source.page,
    )
