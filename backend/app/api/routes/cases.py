"""Cases: create an empty case, list, read and delete."""

from __future__ import annotations

import uuid
from http import HTTPStatus

from fastapi import APIRouter, Response

from app.api.dependencies import CaseServiceDep
from app.api.schemas.cases import (
    CaseDetail,
    CaseSummary,
    CreateCaseRequest,
    PolicyOut,
    case_detail,
    case_summary,
    policy_out,
)

router = APIRouter(tags=["cases"])


@router.post("/cases", response_model=CaseDetail, status_code=HTTPStatus.CREATED)
def create_case(body: CreateCaseRequest, service: CaseServiceDep) -> CaseDetail:
    """An empty case; pass its id as ``caseId`` to /preclaim or /postclaim of the same stage."""
    return case_detail(service.create(body.stage))


@router.get("/cases", response_model=list[CaseSummary])
def list_cases(service: CaseServiceDep) -> list[CaseSummary]:
    """Most recent cases first (at most CASES_LIST_LIMIT)."""
    return [case_summary(case) for case in service.list_recent()]


@router.get("/cases/{case_id}", response_model=CaseDetail)
def get_case(case_id: uuid.UUID, service: CaseServiceDep) -> CaseDetail:
    return case_detail(service.get(case_id))


@router.delete("/cases/{case_id}", status_code=HTTPStatus.NO_CONTENT, response_class=Response)
def delete_case(case_id: uuid.UUID, service: CaseServiceDep) -> Response:
    """Delete the case, its findings, audit entries and files; and the policy index if unused."""
    service.delete(case_id)
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.get("/policies", response_model=list[PolicyOut], tags=["policies"])
def list_policies(service: CaseServiceDep) -> list[PolicyOut]:
    """Policies uploaded before, to reuse by ``policyId`` without uploading again."""
    return [policy_out(policy) for policy in service.list_policies()]
