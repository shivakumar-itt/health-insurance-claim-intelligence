"""Post-claim analysis: the insurer's statements, the clause each relies on, a letter audit from the
rules engine's findings, missing evidence, next steps and - only with grounds - a grievance draft.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

from app.core.errors import InvalidInputError
from app.domain.entities import (
    Case,
    ClaimContext,
    ExtractedField,
    Finding,
    JsonObject,
    TreatmentFacts,
)
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    DocumentType,
    FieldName,
    PostClaimResult,
    RejectionBasis,
)
from app.domain.rules.base import most_severe
from app.domain.rules.result_rules import decide_post_claim_result
from app.domain.value_objects import Money, SourceRef
from app.services.analysis_common import (
    AnalysisToolkit,
    DecidedCase,
    LetterResults,
    agreed_value,
    complete_analysis,
    optional_money,
    read_claim_fields,
)
from app.services.case_workflow import (
    AnalysisUploads,
    CaseInputs,
    CaseWorkflow,
    PreparedCase,
    ReadDocument,
)
from app.services.grievance import GrievanceDrafter
from app.services.letter_audit import (
    AccidentReader,
    AuditedStatement,
    LetterAuditor,
    LetterReader,
    LetterReading,
    grounds_for,
)
from app.services.policy_reader import CaseConditions, PolicyReading

LETTERS_REQUIRED: Final = 1
# Fields that name the treatment, in order of preference, when the user does not enter it.
TREATMENT_FIELDS: Final = (FieldName.TREATMENT, FieldName.DIAGNOSIS)


@dataclass(frozen=True, slots=True)
class PostClaimDetails:
    treatment: str | None = None
    pre_existing_condition: bool | None = None
    room_rent_per_day: Decimal | None = None

    def to_json(self) -> JsonObject:
        return {
            "treatment": self.treatment,
            "pre_existing_condition": self.pre_existing_condition,
            "room_rent_per_day": (
                None if self.room_rent_per_day is None else str(self.room_rent_per_day)
            ),
        }


@dataclass(frozen=True, slots=True)
class LetterTools:
    reader: LetterReader
    accidents: AccidentReader
    auditor: LetterAuditor
    drafter: GrievanceDrafter


class PostClaimService:
    def __init__(
        self, workflow: CaseWorkflow, toolkit: AnalysisToolkit, letter: LetterTools
    ) -> None:
        self._workflow = workflow
        self._toolkit = toolkit
        self._letter = letter

    def analyse(
        self, case_id: uuid.UUID | None, uploads: AnalysisUploads, details: PostClaimDetails
    ) -> Case:
        uploads.check(self._workflow.limits)
        if uploads.count(DocumentType.REJECTION_LETTER) != LETTERS_REQUIRED:
            msg = "Upload exactly one rejection letter"
            raise InvalidInputError(msg)
        case = self._workflow.open_case(CaseStage.POST_CLAIM, case_id)
        try:
            prepared = self._workflow.load(
                case, uploads, CaseInputs(details.to_json(), details.treatment, None)
            )
            return self._analyse(prepared, details)
        except Exception as exc:
            self._workflow.fail(case, exc)
            raise

    def _analyse(self, prepared: PreparedCase, details: PostClaimDetails) -> Case:
        kit, policy_id = self._toolkit, prepared.policy.policy_id
        letter_doc = _letter(prepared)
        letter = self._letter.reader.read(letter_doc.chunks, letter_doc.document_id)
        claim_fields = read_claim_fields(kit.extractor, kit.config, prepared.documents)
        treatment = _treatment_facts(details, claim_fields, letter)
        reading = kit.policy_reader.read(
            policy_id,
            CaseConditions(
                treatment=_treatment(details, claim_fields),
                accident_source=self._letter.accidents.find(letter.statements, prepared.documents),
                pre_existing_condition=details.pre_existing_condition,
                non_disclosure_concern=treatment.non_disclosure_concern,
            ),
        )
        fields = (*reading.schedule_fields, *claim_fields)
        context = ClaimContext(
            stage=CaseStage.POST_CLAIM,
            policy=reading.facts,
            treatment=treatment,
            extracted_fields=fields,
        )
        evaluation = kit.engine.evaluate(context, kit.rules)
        audited = self._audit(policy_id, letter, evaluation.findings)
        result = _result(audited)
        explained = kit.explainer.explain(evaluation.findings, _clause_texts(reading, audited))
        draft = (
            self._letter.drafter.draft(
                letter.insurer_reason, grounds_for(audited, evaluation.findings)
            )
            if result is PostClaimResult.GROUNDS_TO_CHALLENGE
            else None
        )
        return complete_analysis(
            self._workflow,
            kit,
            DecidedCase(prepared, CaseStage.POST_CLAIM, reading, fields, evaluation, result),
            explained,
            LetterResults(letter.insurer_reason, audited, draft),
        )

    def _audit(
        self, policy_id: str, letter: LetterReading, findings: Sequence[Finding]
    ) -> tuple[AuditedStatement, ...]:
        auditor = self._letter.auditor
        clauses = [auditor.locate_clause(policy_id, s) for s in letter.statements]
        return tuple(auditor.audit(letter.statements, clauses, findings))


def _treatment_facts(
    details: PostClaimDetails, claim_fields: Sequence[ExtractedField], letter: LetterReading
) -> TreatmentFacts:
    """What the claim papers agree on, with what the user entered."""
    admission = agreed_value(claim_fields, FieldName.ADMISSION_DATE, date)
    amount = agreed_value(claim_fields, FieldName.TOTAL_AMOUNT, Money)
    stay = agreed_value(claim_fields, FieldName.LENGTH_OF_STAY_DAYS, int)
    return TreatmentFacts(
        treatment_date=None if admission is None else admission.value,
        treatment_date_source=None if admission is None else admission.source,
        claim_amount=None if amount is None else amount.value,
        room_rent_per_day=optional_money(details.room_rent_per_day),
        stay_days=None if stay is None else stay.value,
        non_disclosure_concern=any(
            s.basis is RejectionBasis.NON_DISCLOSURE for s in letter.statements
        ),
    )


def _result(audited: Sequence[AuditedStatement]) -> PostClaimResult:
    return decide_post_claim_result(
        clause_located=any(item.clause is not None for item in audited),
        basis_outcome=most_severe(item.basis_outcome for item in audited)
        or CheckOutcome.NOT_APPLICABLE,
        letter_audit=[item.status for item in audited],
    )


def _clause_texts(
    reading: PolicyReading, audited: Sequence[AuditedStatement]
) -> dict[SourceRef, str]:
    """The clauses behind the findings, and those found for the letter's statements."""
    texts = dict(reading.clause_texts)
    for item in audited:
        if item.clause is not None and item.clause_text is not None:
            texts.setdefault(item.clause, item.clause_text)
    return texts


def _letter(prepared: PreparedCase) -> ReadDocument:
    return next(
        item
        for item in prepared.documents
        if item.document.doc_type is DocumentType.REJECTION_LETTER
    )


def _treatment(details: PostClaimDetails, fields: Sequence[ExtractedField]) -> str:
    """The treatment the user entered, else the one the claim papers agree on, else unknown."""
    if details.treatment and details.treatment.strip():
        return details.treatment.strip()
    for name in TREATMENT_FIELDS:
        found = agreed_value(fields, name, str)
        if found is not None:
            return found.value
    return ""
