"""Typed ``Annotated`` aliases for the container providers, used in route signatures."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.container import (
    ContainerDep,
    get_case_service,
    get_chat_service,
    get_consistency_service,
    get_health_service,
    get_plan_catalogue_service,
    get_plan_chat_service,
    get_postclaim_service,
    get_preclaim_service,
    get_settings,
)
from app.core.settings import Settings
from app.services.case_service import CaseService
from app.services.chat_service import ChatService
from app.services.consistency_service import ConsistencyService
from app.services.health_service import HealthService
from app.services.plan_catalogue import PlanCatalogueService
from app.services.plan_chat import PlanChatService
from app.services.postclaim_service import PostClaimService
from app.services.preclaim_service import PreClaimService
from app.services.uploads import UploadLimits


def get_upload_limits(container: ContainerDep) -> UploadLimits:
    return container.upload_limits


SettingsDep = Annotated[Settings, Depends(get_settings)]
HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]
CaseServiceDep = Annotated[CaseService, Depends(get_case_service)]
PreClaimServiceDep = Annotated[PreClaimService, Depends(get_preclaim_service)]
PostClaimServiceDep = Annotated[PostClaimService, Depends(get_postclaim_service)]
ConsistencyServiceDep = Annotated[ConsistencyService, Depends(get_consistency_service)]
PlanCatalogueServiceDep = Annotated[PlanCatalogueService, Depends(get_plan_catalogue_service)]
ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
PlanChatServiceDep = Annotated[PlanChatService, Depends(get_plan_chat_service)]
UploadLimitsDep = Annotated[UploadLimits, Depends(get_upload_limits)]
