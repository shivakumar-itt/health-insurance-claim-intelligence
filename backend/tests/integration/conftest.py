"""Integration fixtures. These tests need `make up` (Docker Compose) to be running;
they fail loudly, never skip silently, when a service is unreachable."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from app.core.settings import Settings
from tests.conftest import load_test_settings


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    loaded = load_test_settings()
    engine = create_engine(
        loaded.database_url,
        poolclass=NullPool,
        connect_args={"connect_timeout": loaded.db_connect_timeout_seconds},
    )
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        pytest.fail(
            f"PostgreSQL is not reachable at {loaded.postgres_host}:{loaded.postgres_port}. "
            "Start the services with `make up` (or `./tasks.ps1 up`)."
        )
    finally:
        engine.dispose()
    return loaded


@pytest.fixture
def scratch_engine(live_settings: Settings) -> Iterator[Engine]:
    """Create an empty database, yield an engine for it, then drop it."""
    name = f"scratch_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(
        live_settings.database_url, poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    engine = create_engine(live_settings.database_url.set(database=name), poolclass=NullPool)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def qdrant_client(live_settings: Settings) -> Iterator[QdrantClient]:
    client = QdrantClient(
        url=str(live_settings.qdrant_url),
        timeout=live_settings.qdrant_timeout_seconds,
        check_compatibility=False,
    )
    try:
        client.get_collections()
    except (UnexpectedResponse, ResponseHandlingException):
        pytest.fail(
            f"Qdrant is not reachable at {live_settings.qdrant_url}. "
            "Start the services with `make up` (or `./tasks.ps1 up`)."
        )
    yield client
    client.close()


@pytest.fixture
def scratch_collection(qdrant_client: QdrantClient) -> Iterator[str]:
    """A throw-away collection name; the collection is dropped afterwards."""
    name = f"scratch_test_{uuid.uuid4().hex[:12]}"
    try:
        yield name
    finally:
        if qdrant_client.collection_exists(name):
            qdrant_client.delete_collection(name)
