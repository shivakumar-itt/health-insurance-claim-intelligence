"""Request and response bodies for cases, analyses and stored policies."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Final

from pydantic import Field

from app.api.schemas.base import ApiModel
from app.domain.entities import Case, CaseDocument
from app.domain.enums import CaseStage, CaseStatus, DocumentType, Likelihood, PostClaimResult
from app.domain.ports import StoredPolicy
from app.services.postclaim_service import PostClaimDetails
from app.services.preclaim_service import PreClaimDetails
from app.services.report import AnalysisReport

# Input-size limits (technical, not business rules): long enough for any treatment name.
TREATMENT_MAX_LENGTH: Final = 200
MAX_STAY_DAYS: Final = 3650

Treatment = Annotated[str, Field(min_length=1, max_length=TREATMENT_MAX_LENGTH)]
Amount = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
StayDays = Annotated[int, Field(ge=0, le=MAX_STAY_DAYS)]


class CreateCaseRequest(ApiModel):
    stage: CaseStage


class PreClaimDetailsIn(ApiModel):
    treatment: Treatment
    planned_date: date | None = None
    estimated_cost: Amount | None = None
    room_rent_per_day: Amount | None = None
    stay_days: StayDays | None = None
    pre_existing_condition: bool | None = None
    accident: bool = False
    non_disclosure_concern: bool = False

    def to_details(self) -> PreClaimDetails:
        return PreClaimDetails(
            treatment=self.treatment.strip(),
            planned_date=self.planned_date,
            estimated_cost=self.estimated_cost,
            room_rent_per_day=self.room_rent_per_day,
            stay_days=self.stay_days,
            pre_existing_condition=self.pre_existing_condition,
            accident=self.accident,
            non_disclosure_concern=self.non_disclosure_concern,
        )


class PostClaimDetailsIn(ApiModel):
    treatment: Treatment | None = None
    pre_existing_condition: bool | None = None
    room_rent_per_day: Amount | None = None

    def to_details(self) -> PostClaimDetails:
        return PostClaimDetails(
            treatment=None if self.treatment is None else self.treatment.strip(),
            pre_existing_condition=self.pre_existing_condition,
            room_rent_per_day=self.room_rent_per_day,
        )


class DocumentOut(ApiModel):
    id: uuid.UUID
    document_type: DocumentType
    file_name: str
    page_count: int | None


class CaseSummary(ApiModel):
    id: uuid.UUID
    stage: CaseStage
    status: CaseStatus
    created_at: datetime
    treatment: str | None
    result: Likelihood | PostClaimResult | None
    policy_id: str | None
    document_count: int


class CaseDetail(CaseSummary):
    treatment_date: date | None
    documents: list[DocumentOut]
    report: AnalysisReport | None


class PolicyOut(ApiModel):
    policy_id: str
    file_name: str
    page_count: int | None
    last_used_at: datetime


def _document_out(document: CaseDocument) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        document_type=document.doc_type,
        file_name=document.file_name,
        page_count=document.page_count,
    )


def case_summary(case: Case) -> CaseSummary:
    return CaseSummary(
        id=case.id,
        stage=case.stage,
        status=case.status,
        created_at=case.created_at,
        treatment=case.treatment,
        result=case.result,
        policy_id=case.policy_id,
        document_count=len(case.documents),
    )


def case_detail(case: Case) -> CaseDetail:
    return CaseDetail(
        **case_summary(case).model_dump(),
        treatment_date=case.treatment_date,
        documents=[_document_out(document) for document in case.documents],
        report=None if case.report is None else AnalysisReport.model_validate(case.report),
    )


def policy_out(policy: StoredPolicy) -> PolicyOut:
    return PolicyOut(
        policy_id=policy.policy_id,
        file_name=policy.file_name,
        page_count=policy.page_count,
        last_used_at=policy.last_used_at,
    )
