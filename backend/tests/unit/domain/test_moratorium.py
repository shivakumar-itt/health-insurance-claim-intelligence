from __future__ import annotations

from datetime import date

from app.domain.entities import Finding, PolicyFacts, RuleSet, TreatmentFacts
from app.domain.enums import CheckOutcome, ReasonCode, RuleId, RuleStatus
from app.domain.rules.moratorium import MoratoriumCheck
from app.domain.value_objects import DateRange, Sourced
from tests.unit.domain.builders import (
    active_policy,
    context,
    make_rule,
    make_rule_set,
    policy_page,
    sourced,
)

SINCE = date(2020, 1, 1)
REACHED = date(2025, 1, 1)  # 60 months after SINCE
NOT_REACHED = date(2024, 12, 31)
PERIOD = active_policy(date(2025, 1, 1), date(2025, 12, 31))
VERIFIED = make_rule_set(make_rule(RuleId.MORATORIUM_PERIOD, verified=True))


def _evaluate(
    treatment_date: date | None,
    rules: RuleSet | None = None,
    *,
    concern: bool = True,
    fraud: bool = False,
    since: date | None = SINCE,
    period: Sourced[DateRange] | None = PERIOD,
) -> tuple[Finding, ...]:
    policy = PolicyFacts(
        policy_period=period,
        continuous_cover_since=None if since is None else sourced(since, 2),
        moratorium_clause=policy_page(20),
    )
    treatment = TreatmentFacts(treatment_date, non_disclosure_concern=concern, fraud_alleged=fraud)
    return MoratoriumCheck().evaluate(
        context(policy=policy, treatment=treatment), rules or make_rule_set()
    )


def _single(
    treatment_date: date | None,
    rules: RuleSet | None = None,
    *,
    fraud: bool = False,
    since: date | None = SINCE,
    period: Sourced[DateRange] | None = PERIOD,
) -> Finding:
    (finding,) = _evaluate(treatment_date, rules, fraud=fraud, since=since, period=period)
    return finding


def test_not_run_without_non_disclosure_concern() -> None:
    assert _evaluate(REACHED, concern=False) == ()


def test_reached_and_verified_protects_the_policyholder() -> None:
    finding = _single(REACHED, VERIFIED)
    assert (finding.outcome, finding.reason) == (
        CheckOutcome.SATISFIED,
        ReasonCode.MORATORIUM_REACHED,
    )
    assert finding.sources == (policy_page(2), policy_page(20))
    assert finding.details["completed_months"] == 60


def test_reached_but_unverified_is_never_confident() -> None:
    finding = _single(REACHED)
    assert (finding.outcome, finding.reason) == (
        CheckOutcome.OPEN_CONDITION,
        ReasonCode.RULE_NOT_VERIFIED,
    )
    assert finding.rules_applied[0].status is RuleStatus.APPLIES_NOT_VERIFIED


def test_not_reached_is_open() -> None:
    finding = _single(NOT_REACHED, VERIFIED)
    assert (finding.outcome, finding.reason) == (
        CheckOutcome.OPEN_CONDITION,
        ReasonCode.MORATORIUM_NOT_REACHED,
    )


def test_fraud_allegation_is_an_exception() -> None:
    finding = _single(REACHED, VERIFIED, fraud=True)
    assert finding.reason is ReasonCode.MORATORIUM_FRAUD_EXCEPTION
    assert finding.outcome is CheckOutcome.OPEN_CONDITION


def test_rule_not_applicable_to_policy_period() -> None:
    rules = make_rule_set(
        make_rule(RuleId.MORATORIUM_PERIOD, verified=True, cutoff=date(2026, 1, 1))
    )
    finding = _single(REACHED, rules)
    assert (finding.outcome, finding.reason) == (
        CheckOutcome.OPEN_CONDITION,
        ReasonCode.RULE_DOES_NOT_APPLY,
    )
    assert finding.rules_applied == ()


def test_rule_applicability_unknown() -> None:
    rules = make_rule_set(
        make_rule(RuleId.MORATORIUM_PERIOD, verified=True, cutoff=date(2020, 1, 1))
    )
    finding = _single(REACHED, rules, period=None)
    assert finding.reason is ReasonCode.RULE_APPLICABILITY_UNKNOWN


def test_missing_cover_start() -> None:
    finding = _single(REACHED, since=None)
    assert (finding.outcome, finding.reason) == (
        CheckOutcome.MISSING_INFORMATION,
        ReasonCode.CONTINUOUS_COVER_START_MISSING,
    )


def test_missing_reference_date() -> None:
    assert _single(None).reason is ReasonCode.TREATMENT_DATE_MISSING
