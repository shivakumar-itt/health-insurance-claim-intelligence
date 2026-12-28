from __future__ import annotations

from http import HTTPStatus

from fastapi import APIRouter, Request, Response

from app.api.dependencies import HealthServiceDep, SettingsDep
from app.api.schemas.health import HealthResponse
from app.services.health_service import OverallStatus

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health(
    request: Request,
    response: Response,
    service: HealthServiceDep,
    settings: SettingsDep,
) -> HealthResponse:
    """Liveness and dependency status. Returns 503 when any dependency is down."""
    report = service.check()
    if report.status is not OverallStatus.OK:
        response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
    return HealthResponse(
        status=report.status,
        version=request.app.version,
        environment=settings.app_env,
        components=report.components,
    )
