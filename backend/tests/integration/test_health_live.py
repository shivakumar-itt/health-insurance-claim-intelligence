from __future__ import annotations

from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.integration


def test_health_reports_database_and_vector_store_up(live_settings: Settings) -> None:
    with TestClient(create_app(live_settings)) as client:
        response = client.get(f"{live_settings.api_prefix}/health")
    assert response.status_code == HTTPStatus.OK
    assert response.json()["components"] == {"database": "UP", "vector_store": "UP"}


def test_health_reports_vector_store_down_when_unreachable(live_settings: Settings) -> None:
    unreachable = live_settings.model_copy(update={"qdrant_url": "http://127.0.0.1:1"})
    with TestClient(create_app(unreachable)) as client:
        response = client.get(f"{live_settings.api_prefix}/health")
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["components"]["vector_store"] == "DOWN"


def test_health_reports_database_down_when_unreachable(live_settings: Settings) -> None:
    unreachable = live_settings.model_copy(
        update={"postgres_port": live_settings.postgres_port + 1}
    )
    with TestClient(create_app(unreachable)) as client:
        response = client.get(f"{live_settings.api_prefix}/health")
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["components"]["database"] == "DOWN"
