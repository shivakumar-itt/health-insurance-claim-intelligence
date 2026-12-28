"""HTTP-layer tests with stubbed dependencies (no database or network needed)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from http import HTTPStatus

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.error_handlers import STATUS_BY_ERROR_CODE
from app.container import get_health_service
from app.core.errors import (
    AICreditsExhaustedError,
    AIDailyLimitError,
    ErrorCode,
    NotFoundError,
    UnsupportedFileTypeError,
)
from app.core.settings import AppEnvironment, Settings
from app.infrastructure.parsing.docling_parser import DoclingParser
from app.main import create_app
from app.services.health_service import HealthService
from tests.conftest import load_test_settings
from tests.unit.test_health_service import StubProbe

SENSITIVE_MARKER = "synthetic-sensitive-marker-7f3a"


def _add_failing_routes(app: FastAPI, prefix: str) -> None:
    @app.get(f"{prefix}/_test/not-found")
    def raise_not_found() -> None:
        raise NotFoundError("Case not found.")

    @app.get(f"{prefix}/_test/bad-file")
    def raise_bad_file() -> None:
        raise UnsupportedFileTypeError("Only PDF files are accepted.")

    @app.get(f"{prefix}/_test/no-credit")
    def raise_no_credit() -> None:
        raise AICreditsExhaustedError("testprovider account has no credit left (HTTP 402)")

    @app.get(f"{prefix}/_test/daily-limit")
    def raise_daily_limit() -> None:
        raise AIDailyLimitError("daily limit reached", datetime(2026, 12, 28, tzinfo=UTC))

    @app.get(f"{prefix}/_test/crash")
    def crash() -> None:
        raise RuntimeError(SENSITIVE_MARKER)

    @app.get(f"{prefix}/_test/typed")
    def typed(count: int) -> dict[str, int]:
        return {"count": count}


def _client(settings: Settings, *, healthy: bool = True) -> Iterator[TestClient]:
    app = create_app(settings)
    _add_failing_routes(app, settings.api_prefix)
    app.dependency_overrides[get_health_service] = lambda: HealthService(
        [StubProbe("database", healthy)]
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    yield from _client(settings)


@pytest.mark.parametrize("fails", [False, True])
def test_document_reader_loads_at_start_without_holding_up_or_stopping_the_app(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, *, fails: bool
) -> None:
    app_is_up, loaded = threading.Event(), threading.Event()

    def load(self: DoclingParser) -> None:
        del self
        app_is_up.wait(timeout=5)  # the app must answer before this returns
        loaded.set()
        if fails:
            raise RuntimeError(SENSITIVE_MARKER)

    monkeypatch.setattr(DoclingParser, "preload", load)
    app = create_app(settings.model_copy(update={"docling_preload": True}))
    with TestClient(app) as client:
        assert client.get(f"{settings.api_prefix}/openapi.json").status_code == HTTPStatus.OK
        assert not loaded.is_set()
        app_is_up.set()
        assert loaded.wait(timeout=5)
        assert client.get(f"{settings.api_prefix}/openapi.json").status_code == HTTPStatus.OK


def test_every_error_code_maps_to_an_http_status() -> None:
    assert set(STATUS_BY_ERROR_CODE) == set(ErrorCode)


def test_health_ok(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/health")
    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["status"] == "OK"
    assert body["environment"] == AppEnvironment.TEST.value
    assert body["components"] == {"database": "UP"}
    assert body["version"]


def test_health_degraded_returns_503(settings: Settings) -> None:
    for client in _client(settings, healthy=False):
        response = client.get(f"{settings.api_prefix}/health")
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        assert response.json()["status"] == "DEGRADED"


def test_app_error_is_mapped_to_status_and_error_body(
    client: TestClient, settings: Settings
) -> None:
    response = client.get(f"{settings.api_prefix}/_test/not-found")
    assert response.status_code == HTTPStatus.NOT_FOUND
    body = response.json()
    assert body["code"] == ErrorCode.NOT_FOUND
    assert body["message"] == "Case not found."
    assert body["requestId"] == response.headers[settings.request_id_header]


def test_subclassed_error_keeps_specific_code(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/_test/bad-file")
    assert response.status_code == HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    assert response.json()["code"] == ErrorCode.UNSUPPORTED_FILE_TYPE


def test_no_ai_credit_is_a_503_with_its_own_code(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/_test/no-credit")
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert response.json()["code"] == ErrorCode.AI_CREDITS_EXHAUSTED


def test_daily_ai_limit_says_when_it_ends(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/_test/daily-limit")
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert response.json()["code"] == ErrorCode.AI_DAILY_LIMIT_REACHED
    assert response.json()["retryAt"] == "2026-12-28T00:00:00Z"


def test_unhandled_error_returns_safe_500_without_internals(
    client: TestClient, settings: Settings
) -> None:
    response = client.get(f"{settings.api_prefix}/_test/crash")
    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert response.json()["code"] == ErrorCode.INTERNAL_ERROR
    assert SENSITIVE_MARKER not in response.text


def test_validation_error_does_not_echo_input(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/_test/typed", params={"count": SENSITIVE_MARKER})
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    body = response.json()
    assert body["code"] == ErrorCode.INVALID_INPUT
    assert body["details"][0]["location"] == ["query", "count"]
    assert SENSITIVE_MARKER not in response.text


def test_unknown_route_uses_error_body(client: TestClient, settings: Settings) -> None:
    response = client.get(f"{settings.api_prefix}/does-not-exist")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json()["code"] == ErrorCode.NOT_FOUND


def test_safe_request_id_is_echoed(client: TestClient, settings: Settings) -> None:
    header = settings.request_id_header
    response = client.get(f"{settings.api_prefix}/health", headers={header: "abc-123"})
    assert response.headers[header] == "abc-123"


def test_unsafe_request_id_is_replaced(client: TestClient, settings: Settings) -> None:
    header = settings.request_id_header
    response = client.get(f"{settings.api_prefix}/health", headers={header: "bad id\nforged"})
    assert response.headers[header] != "bad id\nforged"
    assert len(response.headers[header]) == 32


def test_cors_allows_configured_frontend_origin(client: TestClient, settings: Settings) -> None:
    origin = settings.cors_allowed_origins[0]
    response = client.get(f"{settings.api_prefix}/health", headers={"Origin": origin})
    assert response.headers["access-control-allow-origin"] == origin


def test_cors_rejects_other_origins(client: TestClient, settings: Settings) -> None:
    response = client.get(
        f"{settings.api_prefix}/health", headers={"Origin": "http://evil.example"}
    )
    assert "access-control-allow-origin" not in response.headers


def test_api_docs_are_disabled_in_production() -> None:
    production = load_test_settings(app_env=AppEnvironment.PRODUCTION)
    for client in _client(production):
        assert client.get(f"{production.api_prefix}/docs").status_code == HTTPStatus.NOT_FOUND
        response = client.get(f"{production.api_prefix}/openapi.json")
        assert response.status_code == HTTPStatus.NOT_FOUND


def test_api_docs_are_available_outside_production(client: TestClient, settings: Settings) -> None:
    assert client.get(f"{settings.api_prefix}/openapi.json").status_code == HTTPStatus.OK
