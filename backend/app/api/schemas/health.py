from __future__ import annotations

from app.api.schemas.base import ApiModel
from app.core.settings import AppEnvironment
from app.services.health_service import ComponentStatus, OverallStatus


class HealthResponse(ApiModel):
    status: OverallStatus
    version: str
    environment: AppEnvironment
    components: dict[str, ComponentStatus]
