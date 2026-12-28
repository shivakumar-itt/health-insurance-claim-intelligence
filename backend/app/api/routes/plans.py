"""Insurance plans read from insurers' public documents (approved versions only)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.dependencies import PlanCatalogueServiceDep
from app.api.schemas.plans import PlanListOut, PlanPageOut, plan_list_out, plan_page_out

router = APIRouter(prefix="/plans", tags=["plans"])


@router.get("", response_model=PlanListOut)
def list_plans(service: PlanCatalogueServiceDep) -> PlanListOut:
    """Every approved plan, by insurer and name, with the filter options."""
    return plan_list_out(service.list_plans())


@router.get("/{plan_id}", response_model=PlanPageOut)
def get_plan(plan_id: str, service: PlanCatalogueServiceDep) -> PlanPageOut:
    """One plan: details with their source page, and the insurer's price tables."""
    return plan_page_out(service.get_plan(plan_id))
