"""Runs the Alembic migrations against a throw-away PostgreSQL database."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.infrastructure.db.chat_repository import SqlChatRepository
from tests.integration.db_helpers import run_alembic as _alembic

pytestmark = pytest.mark.integration

CASE_CHILD_TABLES = ("documents", "extracted_fields", "findings", "chat_messages", "audit_log")
EXPECTED_TABLES = {"cases", "rules", "plan_versions", "chat_conversations", *CASE_CHILD_TABLES}


def test_upgrade_creates_all_tables_and_matches_models(scratch_engine: Engine) -> None:
    _alembic(scratch_engine, "upgrade")
    assert set(inspect(scratch_engine).get_table_names()) >= EXPECTED_TABLES
    _alembic(scratch_engine, "check")  # raises if models and migrations have drifted


def test_case_children_cascade_on_delete(scratch_engine: Engine) -> None:
    _alembic(scratch_engine, "upgrade")
    inspector = inspect(scratch_engine)
    for table in CASE_CHILD_TABLES:
        case_fks = [
            fk for fk in inspector.get_foreign_keys(table) if fk["referred_table"] == "cases"
        ]
        assert case_fks, f"{table} has no foreign key to cases"
        assert all(fk["options"].get("ondelete") == "CASCADE" for fk in case_fks), table


def test_downgrade_removes_all_tables(scratch_engine: Engine) -> None:
    _alembic(scratch_engine, "upgrade")
    _alembic(scratch_engine, "downgrade")
    remaining = set(inspect(scratch_engine).get_table_names()) - {"alembic_version"}
    assert not remaining


def test_messages_saved_before_conversations_existed_are_kept(scratch_engine: Engine) -> None:
    _alembic(scratch_engine, "upgrade", "0003")
    case_id, message_id = uuid.uuid4(), uuid.uuid4()
    with scratch_engine.begin() as connection:
        connection.execute(
            text("INSERT INTO cases (id, stage, status) VALUES (:id, 'PRE_CLAIM', 'ANALYSED')"),
            {"id": case_id},
        )
        connection.execute(
            text(
                "INSERT INTO chat_messages (id, case_id, question, outcome, sources) "
                "VALUES (:id, :case_id, 'Why?', 'ADVICE', '[]')"
            ),
            {"id": message_id, "case_id": case_id},
        )
    _alembic(scratch_engine, "upgrade")
    sessions = sessionmaker(bind=scratch_engine, expire_on_commit=False)
    (message,) = SqlChatRepository(sessions).list_latest(case_id, limit=5)
    assert (message.id, message.plan_ids, message.plan_sources) == (message_id, (), ())
