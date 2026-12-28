"""SqlPlanRepository against a throw-away, migrated PostgreSQL database."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from app.core.errors import NotFoundError
from app.domain.plans import (
    PlanContent,
    PlanDocument,
    PlanFact,
    PlanVersion,
    PlanVersionStatus,
    PriceRow,
    PriceTable,
)
from app.infrastructure.db.plan_repository import SqlPlanRepository
from tests.integration.db_helpers import run_alembic

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
CONTENT = PlanContent(
    uins=("EXAHLIP26001V012526",),
    documents=(PlanDocument("sheet", "Sheet", "https://insurer.example/a.pdf", "0" * 64, 3),),
    facts=(PlanFact("COVER", "₹5 lakh", "Cover of ₹5 lakh", "sheet", 2),),
    price_tables=(
        PriceTable(
            "All India", "One person", False, "sheet", 3, (500_000,), (PriceRow(0, None, (None,)),)
        ),
    ),
    problems=("Not found: Bonus.",),
)


def _draft(plan_id: str = "example-care") -> PlanVersion:
    return PlanVersion(uuid.uuid4(), plan_id, PlanVersionStatus.DRAFT, "1", CONTENT, NOW, NOW)


@pytest.fixture
def plans(scratch_engine: Engine) -> SqlPlanRepository:
    run_alembic(scratch_engine, "upgrade")
    return SqlPlanRepository(sessionmaker(bind=scratch_engine, expire_on_commit=False))


def test_draft_round_trip_and_replacement(plans: SqlPlanRepository) -> None:
    first, second = _draft(), _draft()
    plans.save_draft(first)
    assert plans.get("example-care", PlanVersionStatus.DRAFT) == first
    plans.save_draft(second)
    assert plans.get("example-care", PlanVersionStatus.DRAFT) == second
    later = NOW + timedelta(days=1)
    plans.mark_checked(second.id, later)
    assert plans.get("example-care", PlanVersionStatus.DRAFT) == replace(second, checked_at=later)
    assert plans.list_approved() == []


def test_publish_keeps_one_approved_version(plans: SqlPlanRepository) -> None:
    first, second, other = _draft(), _draft(), _draft("other")
    for days, version in enumerate((first, second, other)):
        plans.save_draft(version)
        plans.publish(version.id, NOW + timedelta(days=days))
    assert {version.id for version in plans.list_approved()} == {second.id, other.id}
    replaced = plans.get("example-care", PlanVersionStatus.REPLACED)
    assert replaced is not None
    assert replaced.id == first.id
    plans.publish(first.id, NOW + timedelta(days=9))  # restore
    assert {version.id for version in plans.list_approved()} == {first.id, other.id}
    with pytest.raises(NotFoundError):
        plans.publish(uuid.uuid4(), NOW)
