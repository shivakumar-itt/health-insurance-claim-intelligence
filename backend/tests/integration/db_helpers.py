"""Alembic helper shared by the database integration tests."""

from __future__ import annotations

from typing import Literal

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

from app.core.settings import PROJECT_ROOT

ALEMBIC_INI = PROJECT_ROOT / "backend" / "alembic.ini"

AlembicAction = Literal["upgrade", "downgrade", "check"]


def run_alembic(engine: Engine, action: AlembicAction, revision: str | None = None) -> None:
    config = Config(str(ALEMBIC_INI))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        if action == "upgrade":
            command.upgrade(config, revision or "head")
        elif action == "downgrade":
            command.downgrade(config, revision or "base")
        else:
            command.check(config)
