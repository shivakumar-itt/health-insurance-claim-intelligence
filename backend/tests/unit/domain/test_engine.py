"""End-to-end rules engine scenarios, including the project document's own examples."""

from __future__ import annotations

from datetime import date

from app.domain.entities import (
    ClaimContext,
    Finding,
    PolicyFacts,
    RuleSet,
    TreatmentFacts,
    WaitingPeriodTerm,
)
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
    RuleGroup,
    WaitingPeriodKind,
)
from app.domain.rules.engine import RulesEngine, default_checks
from app.domain.rules.result_rules import assess_rejection_basis, decide_post_claim_result
from app.domain.value_objects import Duration, Money
from tests.unit.domain.builders import (
    THRESHOLDS,
    active_policy,
    context,
    make_rule_set,
    policy_page,
    sourced,
)

ENGINE = RulesEngine(default_checks(THRESHOLDS))


def _cataract_policy(since: date, months: int = 24) -> PolicyFacts:
    return PolicyFacts(
        policy_period=active_policy(date(2026, 1, 5), date(2027, 1, 4), page=1),
        continuous_cover_since=sourced(since, page=1),
        waiting_periods=(
            WaitingPeriodTerm(
                WaitingPeriodKind.SPECIFIC_ILLNESS,
                Duration.months(months),
                policy_page(12),
                applies=True,
            ),
        ),
    )


def test_pre_claim_document_example_is_unlikely() -> None:
    """Section 8.7 sample: cataract, start 2025-01-05, planned 2026-03-10, 24 months -> UNLIKELY."""
    ctx = context(
        policy=_cataract_policy(date(2025, 1, 5)),
        treatment=TreatmentFacts(date(2026, 3, 10), claim_amount=Money.of(60_000)),
    )
    evaluation = ENGINE.evaluate(ctx, make_rule_set())
    assert evaluation.likelihood is Likelihood.UNLIKELY
    waiting = next(f for f in evaluation.findings if f.finding_type is FindingType.WAITING_PERIOD)
    assert (waiting.details["required"], waiting.details["completed_months"]) == (24, 14)
    assert waiting.sources[0].page == 12
    assert evaluation.payable_estimate is not None
    assert evaluation.payable_estimate.payable == Money.of(60_000)


def test_post_claim_document_example_gives_grounds_to_challenge() -> None:
    """Section 8.8 sample: records show 30 months of cover, 24 are required."""
    ctx = context(
        stage=CaseStage.POST_CLAIM,
        policy=_cataract_policy(date(2023, 9, 1)),
        treatment=TreatmentFacts(date(2026, 3, 10)),
    )
    evaluation = ENGINE.evaluate(ctx, make_rule_set())
    assert evaluation.likelihood is None  # bands are a pre-claim concept
    basis = assess_rejection_basis(RejectionBasis.WAITING_PERIOD, evaluation.findings)
    assert basis is CheckOutcome.SATISFIED
    result = decide_post_claim_result(
        clause_located=True,
        basis_outcome=basis,
        letter_audit=[LetterAuditStatus.CONTRADICTED],
    )
    assert result is PostClaimResult.GROUNDS_TO_CHALLENGE


def test_unverified_cap_makes_the_band_uncertain_not_likely() -> None:
    """Policy says 48 months, the (unverified) cap would be 36: never a confident LIKELY."""
    ctx = context(
        policy=_cataract_policy(date(2025, 1, 5), months=48),
        treatment=TreatmentFacts(date(2028, 6, 1)),
    )
    evaluation = ENGINE.evaluate(ctx, make_rule_set())
    assert evaluation.likelihood is Likelihood.UNCERTAIN


def test_all_clear_is_likely() -> None:
    ctx = context(
        policy=_cataract_policy(date(2023, 1, 1)),
        treatment=TreatmentFacts(date(2026, 3, 10)),
    )
    assert ENGINE.evaluate(ctx, make_rule_set()).likelihood is Likelihood.LIKELY


def test_missing_essentials_cannot_estimate() -> None:
    assert ENGINE.evaluate(context(), make_rule_set()).likelihood is Likelihood.CANNOT_ESTIMATE


def test_every_confident_finding_cites_a_source() -> None:
    ctx = context(
        policy=_cataract_policy(date(2025, 1, 5)),
        treatment=TreatmentFacts(date(2026, 3, 10), non_disclosure_concern=True),
    )
    for finding in ENGINE.evaluate(ctx, make_rule_set()).findings:
        if finding.outcome in (
            CheckOutcome.SATISFIED,
            CheckOutcome.BLOCKING,
            CheckOutcome.OPEN_CONDITION,
        ):
            assert finding.sources, finding


def test_findings_follow_rule_group_order() -> None:
    ctx = context(
        policy=_cataract_policy(date(2025, 1, 5)),
        treatment=TreatmentFacts(date(2026, 3, 10), non_disclosure_concern=True),
    )
    types = [f.finding_type for f in ENGINE.evaluate(ctx, make_rule_set()).findings]
    assert types == [FindingType.POLICY_STATUS, FindingType.WAITING_PERIOD, FindingType.MORATORIUM]


def test_default_checks_cover_every_rule_group() -> None:
    assert {check.group for check in default_checks(THRESHOLDS)} == set(RuleGroup)


class _AlwaysOpenCheck:
    """A custom rule group, to show the engine is open for extension."""

    group = RuleGroup.EXCLUSIONS_LIMITS

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        del context, rules
        return (
            Finding(
                FindingType.EXCLUSION,
                CheckOutcome.OPEN_CONDITION,
                ReasonCode.EXCLUSION_MAY_APPLY,
                (policy_page(1),),
            ),
        )


def test_engine_accepts_custom_checks() -> None:
    evaluation = RulesEngine([_AlwaysOpenCheck()]).evaluate(context(), make_rule_set())
    assert evaluation.likelihood is Likelihood.UNCERTAIN
