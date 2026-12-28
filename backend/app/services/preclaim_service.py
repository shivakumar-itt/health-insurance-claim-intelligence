"""Pre-claim analysis: coverage, waiting periods, exclusions, limits and deductions, consistency,
document checklist and the likelihood band - decided by the rules engine, explained by the model."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.core.errors import DomainInvariantError
from app.domain.entities import (
    Case,
    ClaimContext,
    JsonObject,
    TreatmentFacts,
)
from app.domain.enums import CaseStage
from app.services.analysis_common import (
    AnalysisToolkit,
    DecidedCase,
    complete_analysis,
    optional_money,
    read_claim_fields,
)
from app.services.case_workflow import AnalysisUploads, CaseInputs, CaseWorkflow, PreparedCase
from app.services.policy_reader import CaseConditions


@dataclass(frozen=True, slots=True)
class PreClaimDetails:
    """What the policyholder tells us about the planned treatment."""

    treatment: str
    planned_date: date | None = None
    estimated_cost: Decimal | None = None
    room_rent_per_day: Decimal | None = None
    stay_days: int | None = None
    pre_existing_condition: bool | None = None
    accident: bool = False
    non_disclosure_concern: bool = False

    def to_json(self) -> JsonObject:
        return {
            "treatment": self.treatment,
            "planned_date": None if self.planned_date is None else self.planned_date.isoformat(),
            "estimated_cost": None if self.estimated_cost is None else str(self.estimated_cost),
            "room_rent_per_day": (
                None if self.room_rent_per_day is None else str(self.room_rent_per_day)
            ),
            "stay_days": self.stay_days,
            "pre_existing_condition": self.pre_existing_condition,
            "accident": self.accident,
            "non_disclosure_concern": self.non_disclosure_concern,
        }


class PreClaimService:
    def __init__(self, workflow: CaseWorkflow, toolkit: AnalysisToolkit) -> None:
        self._workflow = workflow
        self._toolkit = toolkit

    def analyse(
        self, case_id: uuid.UUID | None, uploads: AnalysisUploads, details: PreClaimDetails
    ) -> Case:
        uploads.check(self._workflow.limits)
        case = self._workflow.open_case(CaseStage.PRE_CLAIM, case_id)
        try:
            prepared = self._workflow.load(
                case,
                uploads,
                CaseInputs(details.to_json(), details.treatment, details.planned_date),
            )
            return self._analyse(prepared, details)
        except Exception as exc:
            self._workflow.fail(case, exc)
            raise

    def _analyse(self, prepared: PreparedCase, details: PreClaimDetails) -> Case:
        kit = self._toolkit
        reading = kit.policy_reader.read(
            prepared.policy.policy_id,
            CaseConditions(
                treatment=details.treatment,
                accident=details.accident,
                pre_existing_condition=details.pre_existing_condition,
                non_disclosure_concern=details.non_disclosure_concern,
            ),
        )
        fields = (
            *reading.schedule_fields,
            *read_claim_fields(kit.extractor, kit.config, prepared.documents),
        )
        context = ClaimContext(
            stage=CaseStage.PRE_CLAIM,
            policy=reading.facts,
            treatment=TreatmentFacts(
                treatment_date=details.planned_date,
                claim_amount=optional_money(details.estimated_cost),
                room_rent_per_day=optional_money(details.room_rent_per_day),
                stay_days=details.stay_days,
                non_disclosure_concern=details.non_disclosure_concern,
            ),
            extracted_fields=fields,
        )
        evaluation = kit.engine.evaluate(context, kit.rules)
        if evaluation.likelihood is None:  # pragma: no cover - the engine always sets it here
            msg = "Pre-claim evaluation produced no likelihood"
            raise DomainInvariantError(msg)
        explained = kit.explainer.explain(evaluation.findings, reading.clause_texts)
        decided = DecidedCase(
            prepared, CaseStage.PRE_CLAIM, reading, fields, evaluation, evaluation.likelihood
        )
        return complete_analysis(self._workflow, kit, decided, explained)
