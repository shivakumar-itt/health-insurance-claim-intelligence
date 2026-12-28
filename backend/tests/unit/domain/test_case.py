from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from app.core.errors import DomainInvariantError
from app.domain.entities import Case, CaseDocument
from app.domain.enums import CaseStage, CaseStatus, DocumentType, Likelihood, PostClaimResult

NOW = datetime(2026, 1, 15, 10, 30, tzinfo=UTC)
POLICY_HASH = "a" * 64


def _document(
    doc_type: DocumentType = DocumentType.POLICY,
    *,
    policy_id: str | None = None,
    page_count: int | None = None,
) -> CaseDocument:
    return CaseDocument(
        id=uuid.uuid4(),
        doc_type=doc_type,
        file_name="synthetic.pdf",
        storage_key="cases/x/y.pdf",
        content_hash=POLICY_HASH,
        page_count=page_count,
        policy_id=policy_id,
    )


@pytest.mark.parametrize(
    ("stage", "result"),
    [
        (CaseStage.PRE_CLAIM, Likelihood.LIKELY),
        (CaseStage.POST_CLAIM, PostClaimResult.CANNOT_ASSESS),
    ],
)
def test_result_matching_the_stage_is_accepted(
    stage: CaseStage, result: Likelihood | PostClaimResult
) -> None:
    case = Case(
        id=uuid.uuid4(), stage=stage, status=CaseStatus.ANALYSED, created_at=NOW, result=result
    )
    assert case.result is result


@pytest.mark.parametrize(
    ("stage", "result"),
    [
        (CaseStage.PRE_CLAIM, PostClaimResult.GROUNDS_TO_CHALLENGE),
        (CaseStage.POST_CLAIM, Likelihood.UNLIKELY),
    ],
)
def test_result_of_the_other_stage_is_rejected(
    stage: CaseStage, result: Likelihood | PostClaimResult
) -> None:
    with pytest.raises(DomainInvariantError, match="cannot have result"):
        Case(
            id=uuid.uuid4(), stage=stage, status=CaseStatus.ANALYSED, created_at=NOW, result=result
        )


def test_same_document_twice_is_rejected() -> None:
    document = _document()
    with pytest.raises(DomainInvariantError, match="twice"):
        Case(
            id=uuid.uuid4(),
            stage=CaseStage.PRE_CLAIM,
            status=CaseStatus.CREATED,
            created_at=NOW,
            documents=(document, document),
        )


def test_only_the_policy_document_carries_a_policy_id() -> None:
    assert _document(policy_id=POLICY_HASH).policy_id == POLICY_HASH
    with pytest.raises(DomainInvariantError, match="policy_id"):
        _document(DocumentType.HOSPITAL_BILL, policy_id=POLICY_HASH)


def test_page_count_must_be_positive() -> None:
    with pytest.raises(DomainInvariantError, match="page"):
        _document(page_count=0)
