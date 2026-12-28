from __future__ import annotations

import uuid

import pytest

from app.core.errors import NotFoundError
from app.domain.enums import CaseStage, CaseStatus, DocumentType
from app.services.preclaim_service import PreClaimDetails
from tests.unit.services.harness import Harness

DETAILS = PreClaimDetails(treatment="Appendix removal", pre_existing_condition=False)


def test_create_and_get() -> None:
    harness = Harness()
    service = harness.cases()
    created = service.create(CaseStage.PRE_CLAIM)
    assert created.status is CaseStatus.CREATED
    assert service.get(created.id) == created
    assert harness.repository.actions(created.id) == ["CASE_CREATED"]
    assert service.list_recent() == [created]


def test_unknown_case_is_not_found() -> None:
    with pytest.raises(NotFoundError):
        Harness().cases().get(uuid.uuid4())


def test_delete_removes_files_and_keeps_policy_still_in_use() -> None:
    harness = Harness()
    claim = harness.document(DocumentType.CLAIM_FORM, "Claim form. Patient: Test Person Alpha.")
    first = harness.preclaim().analyse(None, harness.uploads(harness.policy(), claim), DETAILS)
    second = harness.preclaim().analyse(None, harness.uploads(harness.policy()), DETAILS)
    assert first.policy_id is not None

    harness.cases().delete(first.id)
    assert first.id not in harness.repository.cases
    assert not [key for key in harness.storage.files if key.startswith(f"cases/{first.id}/")]
    assert harness.store.has_policy(first.policy_id)  # still used by the second case

    harness.cases().delete(second.id)
    assert not harness.store.has_policy(first.policy_id)
    assert not [key for key in harness.storage.files if key.startswith("policies/")]


def test_delete_unknown_case_is_not_found() -> None:
    with pytest.raises(NotFoundError):
        Harness().cases().delete(uuid.uuid4())
