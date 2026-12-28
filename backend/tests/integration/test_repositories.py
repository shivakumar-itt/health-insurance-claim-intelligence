"""SqlCaseRepository against a throw-away, migrated PostgreSQL database."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.core.errors import ConflictError, ExternalServiceError, NotFoundError
from app.core.settings import Settings
from app.domain.entities import Case, CaseDocument, ExtractedField, Finding
from app.domain.enums import (
    AuditAction,
    CaseStage,
    CaseStatus,
    CheckOutcome,
    DocumentType,
    FieldName,
    FindingType,
    Likelihood,
    PostClaimResult,
    ReasonCode,
)
from app.domain.ports import AuditEntry, ExplainedFinding
from app.domain.value_objects import Money, SourceRef
from app.infrastructure.db.models import (
    AuditLogRecord,
    DocumentRecord,
    ExtractedFieldRecord,
    FindingRecord,
)
from app.infrastructure.db.repositories import SqlCaseRepository
from tests.integration.db_helpers import run_alembic

pytestmark = pytest.mark.integration

POLICY_HASH = "c" * 64
CREATED = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)


@pytest.fixture
def repository(scratch_engine: Engine) -> SqlCaseRepository:
    run_alembic(scratch_engine, "upgrade")
    return SqlCaseRepository(sessionmaker(bind=scratch_engine, expire_on_commit=False))


def _document(doc_type: DocumentType, *, policy_id: str | None = None) -> CaseDocument:
    return CaseDocument(
        id=uuid.uuid4(),
        doc_type=doc_type,
        file_name=f"synthetic-{doc_type.value.lower()}.pdf",
        storage_key=f"cases/x/{uuid.uuid4()}.pdf",
        content_hash=POLICY_HASH if policy_id else "d" * 64,
        page_count=3,
        policy_id=policy_id,
        is_indexed=policy_id is not None,
    )


def _case(created_at: datetime = CREATED, **changes: Any) -> Case:
    case = Case(
        id=uuid.uuid4(),
        stage=CaseStage.PRE_CLAIM,
        status=CaseStatus.CREATED,
        created_at=created_at,
        policy_id=POLICY_HASH,
        treatment="Synthetic cataract surgery",
        treatment_date=date(2026, 4, 2),
        documents=(
            _document(DocumentType.POLICY, policy_id=POLICY_HASH),
            _document(DocumentType.HOSPITAL_BILL),
        ),
        details={"hospital": "Synthetic General Hospital"},
    )
    return replace(case, **changes)


def test_add_then_get_round_trips_every_field(repository: SqlCaseRepository) -> None:
    case = _case()
    repository.add(case)
    loaded = repository.get(case.id)
    assert loaded is not None
    assert loaded == replace(case, documents=loaded.documents)
    assert {d.id for d in loaded.documents} == {d.id for d in case.documents}
    assert set(loaded.documents) == set(case.documents)


def test_get_unknown_case_is_none(repository: SqlCaseRepository) -> None:
    assert repository.get(uuid.uuid4()) is None


def test_adding_the_same_id_twice_is_a_conflict(repository: SqlCaseRepository) -> None:
    case = _case()
    repository.add(case)
    with pytest.raises(ConflictError):
        repository.add(replace(case, documents=()))


def test_update_stores_result_report_and_document_changes(repository: SqlCaseRepository) -> None:
    case = _case()
    repository.add(case)
    policy, bill = case.documents
    summary = _document(DocumentType.DISCHARGE_SUMMARY)
    updated = replace(
        case,
        status=CaseStatus.ANALYSED,
        result=Likelihood.UNCERTAIN,
        report={"findings": [{"type": "WAITING_PERIOD", "page": 2}]},
        documents=(replace(policy, page_count=4), summary),  # bill removed
    )
    repository.update(updated)
    loaded = repository.get(case.id)
    assert loaded is not None
    assert loaded.result is Likelihood.UNCERTAIN
    assert loaded.report == {"findings": [{"type": "WAITING_PERIOD", "page": 2}]}
    assert {d.id: d.page_count for d in loaded.documents} == {policy.id: 4, summary.id: 3}
    assert bill.id not in {d.id for d in loaded.documents}


def test_post_claim_result_round_trips(repository: SqlCaseRepository) -> None:
    case = _case(stage=CaseStage.POST_CLAIM, result=PostClaimResult.GROUNDS_TO_CHALLENGE)
    repository.add(case)
    loaded = repository.get(case.id)
    assert loaded is not None
    assert loaded.result is PostClaimResult.GROUNDS_TO_CHALLENGE


def test_updating_a_missing_case_is_not_found(repository: SqlCaseRepository) -> None:
    with pytest.raises(NotFoundError):
        repository.update(_case())


def test_list_recent_is_newest_first_and_bounded(repository: SqlCaseRepository) -> None:
    cases = [_case(created_at=CREATED + timedelta(days=n)) for n in range(3)]
    for case in cases:
        repository.add(case)
    recent = repository.list_recent(limit=2)
    assert [c.id for c in recent] == [cases[2].id, cases[1].id]


def test_delete_removes_case_and_its_documents(
    repository: SqlCaseRepository, scratch_engine: Engine
) -> None:
    case = _case()
    repository.add(case)
    assert repository.delete(case.id) is True
    assert repository.get(case.id) is None
    assert repository.delete(case.id) is False
    with scratch_engine.connect() as connection:
        remaining = connection.scalar(select(func.count()).select_from(DocumentRecord))
    assert remaining == 0


def test_count_cases_with_policy(repository: SqlCaseRepository) -> None:
    first, second = _case(), _case()
    other = _case(policy_id="e" * 64, documents=())
    for case in (first, second, other):
        repository.add(case)
    assert repository.count_cases_with_policy(POLICY_HASH) == 2
    repository.delete(first.id)
    assert repository.count_cases_with_policy(POLICY_HASH) == 1
    assert repository.count_cases_with_policy("f" * 64) == 0


def test_unreachable_database_is_an_external_service_error(live_settings: Settings) -> None:
    engine = create_engine(
        live_settings.database_url.set(port=live_settings.postgres_port + 1),
        poolclass=NullPool,
        connect_args={"connect_timeout": 1},
    )
    repository = SqlCaseRepository(sessionmaker(bind=engine))
    with pytest.raises(ExternalServiceError, match="database"):
        repository.get(uuid.uuid4())
    engine.dispose()


# ---------------------------------------------------------------- Phase 4 additions


def _findings_for(case: Case) -> list[ExplainedFinding]:
    bill = next(d for d in case.documents if d.doc_type is DocumentType.HOSPITAL_BILL)
    return [
        ExplainedFinding(
            Finding(
                FindingType.WAITING_PERIOD,
                CheckOutcome.SATISFIED,
                ReasonCode.WAITING_PERIOD_COMPLETE,
                (SourceRef.policy_page(2, "2.2"),),
                details={"treatment_date": date(2026, 4, 2), "required": 24},
            ),
            "Explained.",
        ),
        ExplainedFinding(
            Finding(
                FindingType.CO_PAYMENT,
                CheckOutcome.SATISFIED,
                ReasonCode.CO_PAYMENT_APPLIES,
                (SourceRef.document_page(DocumentType.HOSPITAL_BILL, 1, str(bill.id)),),
                deduction=Money.of(1000),
            ),
            None,
        ),
    ]


def _fields_for(case: Case) -> list[ExtractedField]:
    bill = next(d for d in case.documents if d.doc_type is DocumentType.HOSPITAL_BILL)
    return [
        ExtractedField(
            FieldName.TOTAL_AMOUNT,
            Money.of(45000),
            SourceRef.document_page(DocumentType.HOSPITAL_BILL, 1, str(bill.id)),
        ),
        # Policy schedule values are not tied to an uploaded claim document: not stored.
        ExtractedField(FieldName.POLICY_NUMBER, "SYN-A-0001", SourceRef.policy_page(1)),
    ]


def test_save_analysis_stores_case_findings_and_fields(
    repository: SqlCaseRepository, scratch_engine: Engine
) -> None:
    case = _case()
    repository.add(case)
    analysed = replace(
        case, status=CaseStatus.ANALYSED, result=Likelihood.LIKELY, report={"result": "LIKELY"}
    )
    repository.save_analysis(analysed, _findings_for(case), _fields_for(case))
    repository.save_analysis(analysed, _findings_for(case), _fields_for(case))  # replaces

    loaded = repository.get(case.id)
    assert loaded is not None
    assert (loaded.status, loaded.result) == (CaseStatus.ANALYSED, Likelihood.LIKELY)
    with scratch_engine.connect() as connection:
        findings = connection.execute(select(FindingRecord)).all()
        fields = connection.execute(select(ExtractedFieldRecord)).all()
    assert len(findings) == 2
    first = next(f for f in findings if f.finding_type == "WAITING_PERIOD")
    assert (first.status, first.source_kind, first.source_page) == ("SATISFIED", "POLICY", 2)
    assert first.explanation == "Explained."
    assert first.details["details"]["treatment_date"] == "2026-04-02"
    co_pay = next(f for f in findings if f.finding_type == "CO_PAYMENT")
    assert co_pay.source_document_id is not None
    assert co_pay.details["deduction"] == "1000.00"
    assert [(f.field_name, f.value) for f in fields] == [("TOTAL_AMOUNT", "45000.00")]


def test_save_analysis_for_unknown_case(repository: SqlCaseRepository) -> None:
    with pytest.raises(NotFoundError):
        repository.save_analysis(_case(), [], [])


def test_audit_entries_are_deleted_with_the_case(
    repository: SqlCaseRepository, scratch_engine: Engine
) -> None:
    case = _case()
    repository.add(case)
    repository.record_audit(
        AuditEntry(AuditAction.ANALYSIS_COMPLETED, case.id, {"documents": 2}, ("R:S",), "LIKELY")
    )
    repository.save_analysis(case, _findings_for(case), _fields_for(case))
    with scratch_engine.connect() as connection:
        entry = connection.execute(select(AuditLogRecord)).one()
    assert (entry.action, entry.inputs, entry.rules_applied, entry.result) == (
        "ANALYSIS_COMPLETED",
        {"documents": 2},
        ["R:S"],
        "LIKELY",
    )
    assert repository.delete(case.id)
    with scratch_engine.connect() as connection:
        for model in (AuditLogRecord, FindingRecord, ExtractedFieldRecord, DocumentRecord):
            assert connection.execute(select(func.count()).select_from(model)).scalar() == 0


def test_list_policies_one_row_per_policy_latest_upload_first(
    repository: SqlCaseRepository,
) -> None:
    older = _case(created_at=CREATED)
    repository.add(older)
    other_hash = "e" * 64
    newer_doc = replace(
        _document(DocumentType.POLICY, policy_id=other_hash),
        content_hash=other_hash,
        file_name="newer.pdf",
    )
    newer = _case(created_at=CREATED + timedelta(days=1), policy_id=other_hash)
    repository.add(replace(newer, documents=(newer_doc,)))
    policies = repository.list_policies(limit=10)
    assert {p.policy_id for p in policies} == {POLICY_HASH, other_hash}
    assert repository.list_policies(limit=1)[0].policy_id in {POLICY_HASH, other_hash}
    by_id = {p.policy_id: p for p in policies}
    assert by_id[other_hash].file_name == "newer.pdf"
    assert by_id[POLICY_HASH].page_count == 3
