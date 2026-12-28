"""Domain entities: regulatory rules, case facts and findings. Pure Python."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Final

from app.core.errors import ConfigurationError, DomainInvariantError, InvalidInputError
from app.domain.enums import (
    CaseStage,
    CaseStatus,
    ChatOutcome,
    CheckOutcome,
    ConsistencyStatus,
    DocumentType,
    FieldName,
    FindingType,
    Likelihood,
    PostClaimResult,
    ReasonCode,
    RuleGroup,
    RuleId,
    RuleStatus,
    RuleUnit,
    WaitingPeriodKind,
)
from app.domain.plan_suggestions import PlanAdvice
from app.domain.plans import PlanSourceRef
from app.domain.value_objects import (
    PERCENT_MAX,
    PERCENT_MIN,
    DateRange,
    Duration,
    Money,
    Percentage,
    Sourced,
    SourceRef,
)

VERIFY_MARKER: Final = "TODO(verify)"

RuleValue = int | Decimal | tuple[str, ...]
DetailValue = str | int | float | bool | date | Decimal | None
FieldValue = str | date | Money | int

# ====================================================================== rules


@dataclass(frozen=True, slots=True)
class RuleSource:
    document: str
    clause: str
    url: str | None = None


@dataclass(frozen=True, slots=True)
class RuleVerification:
    """Who checked the rule against the authoritative text, and when."""

    verified_on: date
    verified_by: str


@dataclass(frozen=True, slots=True)
class RuleApplicability:
    """When the rule applies.

    - ``stages``: the analysis stages that may use it.
    - ``policy_periods_starting_on_or_after``: if set, the rule applies only to policies whose
      current period started on or after this date (``None`` = no date condition).
    - ``conditions``: human-readable statement of the applicability conditions.
    """

    stages: frozenset[CaseStage]
    conditions: str
    policy_periods_starting_on_or_after: date | None = None


@dataclass(frozen=True, slots=True)
class Rule:
    id: RuleId
    name: str
    group: RuleGroup
    value: RuleValue
    unit: RuleUnit
    source: RuleSource
    effective_date: date
    verified: bool
    applicability: RuleApplicability
    rules_version: str
    notes: str = ""
    verification: RuleVerification | None = None

    def __post_init__(self) -> None:
        self._check_value_matches_unit()
        self._check_verification_evidence()
        if not self.applicability.stages:
            self._fail("must apply to at least one stage")
        if not self.applicability.conditions.strip():
            self._fail("must state its applicability conditions")
        if not self.source.document.strip() or not self.source.clause.strip():
            self._fail("must name its source document and clause")

    def _fail(self, problem: str) -> None:
        msg = f"Rule {self.id.value} {problem}"
        raise ConfigurationError(msg)

    def _check_value_matches_unit(self) -> None:
        value, unit = self.value, self.unit
        if unit in (RuleUnit.MONTHS, RuleUnit.DAYS):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                self._fail(f"with unit {unit} needs a non-negative whole number")
        elif unit is RuleUnit.PERCENT:
            if not isinstance(value, Decimal) or not PERCENT_MIN <= value <= PERCENT_MAX:
                self._fail("with unit PERCENT needs a decimal between 0 and 100")
        elif unit is RuleUnit.AMOUNT_INR:
            if not isinstance(value, Decimal) or value < 0:
                self._fail("with unit AMOUNT_INR needs a non-negative decimal")
        elif unit is RuleUnit.CATEGORY_LIST and (
            not isinstance(value, tuple) or not value or not all(item.strip() for item in value)
        ):
            self._fail("with unit CATEGORY_LIST needs a non-empty list of names")

    def _check_verification_evidence(self) -> None:
        texts = (self.notes, self.source.clause, self.applicability.conditions)
        has_open_todo = any(VERIFY_MARKER in text for text in texts)
        if self.verified:
            if self.verification is None:
                self._fail("is marked verified but has no verified_on/verified_by record")
            if not self.source.url:
                self._fail("is marked verified but has no source URL")
            if has_open_todo:
                self._fail(f"is marked verified but still contains {VERIFY_MARKER}")
        elif not has_open_todo:
            self._fail(f"is not verified and must carry a {VERIFY_MARKER} note")

    def status_for(self, stage: CaseStage, policy_period_start: date | None) -> RuleStatus:
        """Whether this rule applies to a case, and whether it may be used confidently."""
        if stage not in self.applicability.stages:
            return RuleStatus.DOES_NOT_APPLY
        cutoff = self.applicability.policy_periods_starting_on_or_after
        if cutoff is not None:
            if policy_period_start is None:
                return RuleStatus.APPLICABILITY_UNKNOWN
            if policy_period_start < cutoff:
                return RuleStatus.DOES_NOT_APPLY
        return RuleStatus.APPLIES_VERIFIED if self.verified else RuleStatus.APPLIES_NOT_VERIFIED

    def as_duration(self) -> Duration:
        if self.unit not in (RuleUnit.MONTHS, RuleUnit.DAYS) or not isinstance(self.value, int):
            msg = f"Rule {self.id.value} is not a duration"
            raise ConfigurationError(msg)
        return Duration(self.value, self.unit)

    def as_categories(self) -> tuple[str, ...]:
        if self.unit is not RuleUnit.CATEGORY_LIST or not isinstance(self.value, tuple):
            msg = f"Rule {self.id.value} is not a category list"
            raise ConfigurationError(msg)
        return self.value


@dataclass(frozen=True, slots=True)
class RuleSet:
    """All regulatory rules for one load. Every ``RuleId`` must be present (fail fast)."""

    rules: Mapping[RuleId, Rule]
    version: str

    def __post_init__(self) -> None:
        missing = sorted(set(RuleId) - set(self.rules))
        if missing:
            msg = f"Rule set is missing rules: {', '.join(missing)}"
            raise ConfigurationError(msg)
        mismatched = sorted(key for key, rule in self.rules.items() if key is not rule.id)
        if mismatched:
            msg = f"Rule set keys do not match rule ids: {', '.join(mismatched)}"
            raise ConfigurationError(msg)

    def get(self, rule_id: RuleId) -> Rule:
        return self.rules[rule_id]

    def unverified(self) -> tuple[Rule, ...]:
        return tuple(rule for rule in self.rules.values() if not rule.verified)


@dataclass(frozen=True, slots=True)
class AppliedRule:
    """A regulatory rule used for a finding, with how it stood for this case."""

    rule_id: RuleId
    status: RuleStatus

    @classmethod
    def of(cls, rule: Rule, status: RuleStatus) -> AppliedRule:
        return cls(rule.id, status)

    @property
    def is_verified(self) -> bool:
        return self.status is RuleStatus.APPLIES_VERIFIED


# ====================================================================== cases


CaseResult = Likelihood | PostClaimResult
# An opaque JSON document stored with the case (form inputs, the final report). Its shape is owned
# by the service that writes it; the domain only carries it.
JsonObject = Mapping[str, object]

RESULT_TYPE_BY_STAGE: Final[Mapping[CaseStage, type[CaseResult]]] = MappingProxyType(
    {CaseStage.PRE_CLAIM: Likelihood, CaseStage.POST_CLAIM: PostClaimResult}
)


@dataclass(frozen=True, slots=True)
class CaseDocument:
    """An uploaded PDF. ``policy_id`` (a content hash) is set on the policy document only."""

    id: uuid.UUID
    doc_type: DocumentType
    file_name: str
    storage_key: str
    content_hash: str
    page_count: int | None = None
    policy_id: str | None = None
    is_indexed: bool = False

    def __post_init__(self) -> None:
        if self.page_count is not None and self.page_count < 1:
            msg = "A stored document has at least one page"
            raise DomainInvariantError(msg)
        if self.policy_id is not None and self.doc_type is not DocumentType.POLICY:
            msg = "Only the policy document carries a policy_id"
            raise DomainInvariantError(msg)


@dataclass(frozen=True, slots=True)
class Case:
    """A saved pre-claim or post-claim analysis and the documents uploaded for it."""

    id: uuid.UUID
    stage: CaseStage
    status: CaseStatus
    created_at: datetime
    policy_id: str | None = None
    treatment: str | None = None
    treatment_date: date | None = None
    documents: tuple[CaseDocument, ...] = ()
    details: JsonObject | None = None
    result: CaseResult | None = None
    report: JsonObject | None = None

    def __post_init__(self) -> None:
        if self.result is not None and not isinstance(
            self.result, RESULT_TYPE_BY_STAGE[self.stage]
        ):
            msg = f"A {self.stage} case cannot have result {self.result!r}"
            raise DomainInvariantError(msg)
        if len({document.id for document in self.documents}) != len(self.documents):
            msg = "A case cannot hold the same document twice"
            raise DomainInvariantError(msg)


TEXT_OUTCOMES: Final = frozenset({ChatOutcome.ANSWERED, ChatOutcome.PLAN_LIST})
# Older messages with these outcomes have no text.
MODEL_WORDED_OUTCOMES: Final = frozenset(
    {
        ChatOutcome.ANSWERED,
        ChatOutcome.NOT_IN_CASE,
        ChatOutcome.NEW_ANALYSIS_NEEDED,
        ChatOutcome.NOT_IN_PLANS,
        ChatOutcome.NEEDS_CLAIM,
        ChatOutcome.ADVICE,
        ChatOutcome.SMALL_TALK,
        ChatOutcome.EXPLAINED,
        ChatOutcome.OFF_TOPIC,
        ChatOutcome.UNCLEAR,
        ChatOutcome.UNSAFE,
        ChatOutcome.URGENT,
    }
)
ADVICE_OUTCOMES: Final = frozenset(
    {ChatOutcome.ASK_NEEDS, ChatOutcome.SUGGESTED, ChatOutcome.NO_PLAN_FITS}
)


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One question and how it was answered. It belongs either to a case or to a conversation
    outside any case, never to both."""

    id: uuid.UUID
    case_id: uuid.UUID | None
    question: str
    outcome: ChatOutcome
    answer: str | None
    sources: tuple[SourceRef, ...]
    created_at: datetime
    conversation_id: uuid.UUID | None = None
    plan_ids: tuple[str, ...] = ()  # plans it was about, so a follow-up question is understood
    plan_sources: tuple[PlanSourceRef, ...] = ()
    advice: PlanAdvice | None = None  # a step of suggesting plans

    def __post_init__(self) -> None:
        if (self.case_id is None) == (self.conversation_id is None):
            msg = "A chat message belongs to one case or to one conversation"
            raise DomainInvariantError(msg)
        if self.outcome in TEXT_OUTCOMES and not self.answer:
            msg = "An answered chat message has answer text"
            raise DomainInvariantError(msg)
        if self.answer and self.outcome not in TEXT_OUTCOMES | MODEL_WORDED_OUTCOMES:
            msg = f"A chat message with outcome {self.outcome} has no answer text"
            raise DomainInvariantError(msg)
        if (self.outcome in ADVICE_OUTCOMES) != (self.advice is not None):
            msg = "Only a message about suggesting plans has advice, and it always has"
            raise DomainInvariantError(msg)


# ====================================================================== facts


@dataclass(frozen=True, slots=True)
class WaitingPeriodTerm:
    """A waiting period stated in the policy, and whether it applies to this treatment.

    ``applies`` is decided upstream from sourced evidence (e.g. the treatment is in the policy's
    list of specific illnesses, or the condition is pre-existing); ``None`` means unknown.
    ``lifted_by`` is set when the policy lifts the period for accidents and a claim paper shows one:
    the clause and the paper. Then a rejection for this period can be disputed.
    """

    kind: WaitingPeriodKind
    duration: Duration
    source: SourceRef
    applies: bool | None
    lifted_by: tuple[SourceRef, ...] = ()


@dataclass(frozen=True, slots=True)
class ExclusionTerm:
    """A policy exclusion and whether it matches this treatment (``None`` = unclear)."""

    source: SourceRef
    applies: bool | None
    label: str = ""


@dataclass(frozen=True, slots=True)
class LimitTerms:
    sum_insured_remaining: Sourced[Money] | None = None
    sub_limit: Sourced[Money] | None = None
    room_rent_limit_per_day: Sourced[Money] | None = None
    proportionate_deduction_clause: SourceRef | None = None
    co_payment: Sourced[Percentage] | None = None


@dataclass(frozen=True, slots=True)
class PolicyFacts:
    policy_period: Sourced[DateRange] | None = None
    continuous_cover_since: Sourced[date] | None = None
    coverage_breaks: tuple[Sourced[DateRange], ...] = ()
    ported_from_previous_insurer: Sourced[bool] | None = None
    moratorium_clause: SourceRef | None = None
    waiting_periods: tuple[WaitingPeriodTerm, ...] = ()
    exclusions: tuple[ExclusionTerm, ...] = ()
    limits: LimitTerms = field(default_factory=LimitTerms)


@dataclass(frozen=True, slots=True)
class NonPayableCharge:
    """A bill line the policy lists as non-payable (both locations are cited)."""

    amount: Money
    bill_source: SourceRef
    policy_source: SourceRef
    label: str = ""


@dataclass(frozen=True, slots=True)
class TreatmentFacts:
    treatment_date: date | None = None
    treatment_date_source: SourceRef | None = None
    claim_amount: Money | None = None  # estimated cost (pre-claim) or billed amount (post-claim)
    room_rent_per_day: Money | None = None
    stay_days: int | None = None
    non_payable_charges: tuple[NonPayableCharge, ...] = ()
    non_disclosure_concern: bool = False
    fraud_alleged: bool = False

    def __post_init__(self) -> None:
        if self.stay_days is not None and self.stay_days < 0:
            msg = "Length of stay cannot be negative"
            raise InvalidInputError(msg)


@dataclass(frozen=True, slots=True)
class ExtractedField:
    """One field value read from one document page. ``value=None`` means missing/unreadable."""

    field: FieldName
    value: FieldValue | None
    source: SourceRef


@dataclass(frozen=True, slots=True)
class ClaimContext:
    """Everything the rules engine may look at for one case."""

    stage: CaseStage
    policy: PolicyFacts = field(default_factory=PolicyFacts)
    treatment: TreatmentFacts = field(default_factory=TreatmentFacts)
    extracted_fields: tuple[ExtractedField, ...] = ()

    @property
    def policy_period_start(self) -> date | None:
        period = self.policy.policy_period
        return None if period is None else period.value.start


# ====================================================================== results

# Outcomes that state something confidently and therefore need evidence.
SOURCE_REQUIRED_OUTCOMES: Final = frozenset(
    {CheckOutcome.SATISFIED, CheckOutcome.BLOCKING, CheckOutcome.OPEN_CONDITION}
)
# Outcomes that must never rest on a rule that is not verified for this case.
CONFIDENT_OUTCOMES: Final = frozenset({CheckOutcome.SATISFIED, CheckOutcome.BLOCKING})


@dataclass(frozen=True, slots=True)
class Finding:
    """One result of a rule check. Invariants:

    - SATISFIED / BLOCKING / OPEN_CONDITION findings cite at least one source.
    - SATISFIED / BLOCKING findings never rely on a rule that is not verified for the case.
    """

    finding_type: FindingType
    outcome: CheckOutcome
    reason: ReasonCode
    sources: tuple[SourceRef, ...] = ()
    rules_applied: tuple[AppliedRule, ...] = ()
    deduction: Money | None = None
    requires_confirmation: bool = False
    details: Mapping[str, DetailValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.outcome in SOURCE_REQUIRED_OUTCOMES and not self.sources:
            msg = f"{self.finding_type}/{self.reason} is {self.outcome} but cites no source"
            raise DomainInvariantError(msg)
        if self.outcome in CONFIDENT_OUTCOMES and not all(
            rule.is_verified for rule in self.rules_applied
        ):
            msg = f"{self.finding_type}/{self.reason} is {self.outcome} but uses an unverified rule"
            raise DomainInvariantError(msg)


@dataclass(frozen=True, slots=True)
class ConsistencyResult:
    """Comparison of one field across the claim papers (and the policy)."""

    field: FieldName
    status: ConsistencyStatus
    reason: ReasonCode
    values: tuple[ExtractedField, ...]
    similarity: float | None = None


@dataclass(frozen=True, slots=True)
class PayableEstimate:
    """Code-calculated estimate of the payable amount, step by step."""

    claimed: Money
    deductions_total: Money
    payable: Money


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    findings: tuple[Finding, ...]
    likelihood: Likelihood | None  # pre-claim only
    payable_estimate: PayableEstimate | None = None
