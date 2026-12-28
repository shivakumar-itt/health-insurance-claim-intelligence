"""Engine and session factory construction, plus a database health probe.

Nothing here runs at import time: the composition root calls these functions.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ExternalServiceError
from app.core.settings import Settings

logger = logging.getLogger(__name__)

DATABASE_COMPONENT_NAME: Final = "database"
DATABASE_UNAVAILABLE: Final = "The database is unavailable; try again later"


def create_db_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@contextmanager
def transaction(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """One transaction; a database outage becomes ``ExternalServiceError``."""
    try:
        with session_factory.begin() as session:
            yield session
    except OperationalError as exc:
        logger.warning("Database call failed")
        raise ExternalServiceError(DATABASE_UNAVAILABLE) from exc


class DatabaseProbe:
    """Health probe: can we run a trivial query?"""

    name: str = DATABASE_COMPONENT_NAME

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def is_healthy(self) -> bool:
        try:
            with self._engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.warning("Database health probe failed", exc_info=True)
            return False
        return True
