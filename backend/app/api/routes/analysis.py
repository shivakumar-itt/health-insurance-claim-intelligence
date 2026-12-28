"""Analyses (multipart uploads): consistency check, pre-claim and post-claim.

Fields: ``policy`` (PDF) or ``policyId`` (a stored policy), ``documents`` (PDFs) with a parallel
``documentTypes`` list, ``details`` (a JSON object), and optionally ``caseId`` (an empty case made
with POST /cases). Routes are synchronous on purpose: parsing and model calls block, and FastAPI
runs sync routes in its thread pool.
"""

from __future__ import annotations

import uuid
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.dependencies import (
    ConsistencyServiceDep,
    PostClaimServiceDep,
    PreClaimServiceDep,
    UploadLimitsDep,
)
from app.api.schemas.cases import CaseDetail, PostClaimDetailsIn, PreClaimDetailsIn, case_detail
from app.api.uploads import parse_details, read_claim_uploads, read_upload
from app.domain.enums import DocumentType
from app.services.case_workflow import AnalysisUploads
from app.services.consistency_service import ConsistencyCheckResult

router = APIRouter(tags=["analysis"])

PolicyFile = Annotated[UploadFile | None, File(description="The policy PDF")]
PolicyId = Annotated[str | None, Form(alias="policyId", description="A stored policy's id")]
Documents = Annotated[list[UploadFile], File(description="Claim papers (PDF)")]
DocumentTypes = Annotated[list[DocumentType], Form(alias="documentTypes")]
CaseId = Annotated[uuid.UUID | None, Form(alias="caseId")]
Details = Annotated[str, Form(description="JSON object with the analysis details")]


def _uploads(
    policy: UploadFile | None,
    policy_id: str | None,
    documents: list[UploadFile],
    document_types: list[DocumentType],
    limits: UploadLimitsDep,
) -> AnalysisUploads:
    claim = read_claim_uploads(documents, document_types, limits, extra_files=policy is not None)
    return AnalysisUploads(
        policy=None if policy is None else read_upload(policy, limits),
        policy_id=policy_id,
        documents=claim,
    )


@router.post("/consistency", response_model=ConsistencyCheckResult)
def check_consistency(
    *,
    service: ConsistencyServiceDep,
    limits: UploadLimitsDep,
    documents: Documents,
    document_types: DocumentTypes,
    policy: PolicyFile = None,
) -> ConsistencyCheckResult:
    """Compare names, numbers, dates and amounts across the papers. Nothing is stored."""
    claim = read_claim_uploads(documents, document_types, limits, extra_files=policy is not None)
    return service.check(None if policy is None else read_upload(policy, limits), claim)


@router.post("/preclaim", response_model=CaseDetail, status_code=HTTPStatus.CREATED)
def run_preclaim(
    *,
    service: PreClaimServiceDep,
    limits: UploadLimitsDep,
    details: Details,
    policy: PolicyFile = None,
    policy_id: PolicyId = None,
    documents: Documents = [],  # noqa: B006 - FastAPI copies parameter defaults per request
    document_types: DocumentTypes = [],  # noqa: B006
    case_id: CaseId = None,
) -> CaseDetail:
    body = parse_details(PreClaimDetailsIn, details)
    uploads = _uploads(policy, policy_id, documents, document_types, limits)
    return case_detail(service.analyse(case_id, uploads, body.to_details()))


@router.post("/postclaim", response_model=CaseDetail, status_code=HTTPStatus.CREATED)
def run_postclaim(
    *,
    service: PostClaimServiceDep,
    limits: UploadLimitsDep,
    documents: Documents,
    document_types: DocumentTypes,
    details: Details = "{}",
    policy: PolicyFile = None,
    policy_id: PolicyId = None,
    case_id: CaseId = None,
) -> CaseDetail:
    body = parse_details(PostClaimDetailsIn, details)
    uploads = _uploads(policy, policy_id, documents, document_types, limits)
    return case_detail(service.analyse(case_id, uploads, body.to_details()))
