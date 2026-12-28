"""Waiting periods, including regulatory caps (verified / unverified) and renewal breaks."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from app.domain.entities import (
    Finding,
    PolicyFacts,
    RuleSet,
    TreatmentFacts,
    WaitingPeriodTerm,
)
from app.domain.enums import (
    CheckOutcome,
    DocumentType,
    ReasonCode,
    RuleId,
    RuleStatus,
    WaitingPeriodKind,
)
from app.domain.rules.waiting_period import WaitingPeriodCheck
from app.domain.value_objects import DateRange, Duration, Sourced, SourceRef
from tests.unit.domain.builders import (
    active_policy,
    context,
    make_rule,
    make_rule_set,
    policy_page,
    sourced,
)

SPECIFIC = WaitingPeriodKind.SPECIFIC_ILLNESS
SPECIFIC_CAP = RuleId.WAITING_PERIOD_SPECIFIC_ILLNESS_MAX
SINCE = date(2025, 1, 5)
CURRENT_PERIOD = active_policy(date(2026, 1, 5), date(2027, 1, 4))


def _term(
    months: int = 24, applies: bool | None = True, kind: WaitingPeriodKind = SPECIFIC
) -> WaitingPeriodTerm:
    return WaitingPeriodTerm(kind, Duration.months(months), policy_page(12), applies)


def _evaluate(
    term: WaitingPeriodTerm,
    treatment_date: date | None,
    rules: RuleSet | None = None,
    *,
    since: date | None = SINCE,
    period: Sourced[DateRange] | None = CURRENT_PERIOD,
    breaks: tuple[Sourced[DateRange], ...] = (),
) -> Finding:
    policy = PolicyFacts(
        policy_period=period,
        continuous_cover_since=None if since is None else sourced(since, page=1),
        coverage_breaks=breaks,
        waiting_periods=(term,),
    )
    ctx = context(policy=policy, treatment=TreatmentFacts(treatment_date))
    (finding,) = WaitingPeriodCheck().evaluate(ctx, rules or make_rule_set())
    return finding


class TestAccident:
    """The policy lifts the wait for accidents, and a claim paper shows one."""

    CLAUSE, PAPER = policy_page(13), SourceRef.document_page(DocumentType.DISCHARGE_SUMMARY, 1)

    def test_lifted_wait_is_met_and_cites_the_clause_and_the_paper(self) -> None:
        term = replace(_term(applies=False), lifted_by=(self.CLAUSE, self.PAPER))
        finding = _evaluate(term, date(2025, 1, 10))
        assert finding.outcome is CheckOutcome.SATISFIED
        assert finding.reason is ReasonCode.WAITING_PERIOD_LIFTED_FOR_ACCIDENT
        assert finding.sources == (self.CLAUSE, self.PAPER, policy_page(12))

    def test_wait_that_is_not_lifted_stays_not_applicable(self) -> None:
        finding = _evaluate(_term(applies=False), date(2025, 1, 10))
        assert finding.outcome is CheckOutcome.NOT_APPLICABLE


class TestWithoutCap:
    """Policy period (24 months) is shorter than the test cap (36), so the cap never matters."""

    def test_project_document_example_is_blocking(self) -> None:
        # Policy start 2025-01-05, cataract planned 2026-03-10, 24-month waiting (page 12).
        finding = _evaluate(_term(), date(2026, 3, 10))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.BLOCKING,
            ReasonCode.WAITING_PERIOD_NOT_COMPLETE,
        )
        assert finding.details["required"] == 24
        assert finding.details["completed_months"] == 14
        assert finding.sources[0] == policy_page(12)
        assert finding.rules_applied == ()

    def test_complete_on_the_eligible_date(self) -> None:
        finding = _evaluate(_term(), date(2027, 1, 5))
        assert finding.outcome is CheckOutcome.SATISFIED
        assert finding.details["eligible_from"] == date(2027, 1, 5)

    def test_not_complete_the_day_before(self) -> None:
        assert _evaluate(_term(), date(2027, 1, 4)).outcome is CheckOutcome.BLOCKING

    def test_days_based_initial_waiting_period(self) -> None:
        term = WaitingPeriodTerm(
            WaitingPeriodKind.INITIAL, Duration.days(30), policy_page(9), applies=True
        )
        assert _evaluate(term, date(2025, 2, 3)).outcome is CheckOutcome.BLOCKING
        assert _evaluate(term, date(2025, 2, 4)).outcome is CheckOutcome.SATISFIED


class TestPreconditions:
    def test_applicability_unknown_is_missing_information(self) -> None:
        finding = _evaluate(_term(applies=None), date(2026, 3, 10))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.MISSING_INFORMATION,
            ReasonCode.WAITING_PERIOD_APPLICABILITY_UNKNOWN,
        )

    def test_does_not_apply(self) -> None:
        finding = _evaluate(_term(applies=False), date(2026, 3, 10))
        assert finding.outcome is CheckOutcome.NOT_APPLICABLE
        assert finding.sources == (policy_page(12),)

    def test_missing_treatment_date(self) -> None:
        assert _evaluate(_term(), None).reason is ReasonCode.TREATMENT_DATE_MISSING

    def test_missing_continuous_cover_start(self) -> None:
        finding = _evaluate(_term(), date(2026, 3, 10), since=None)
        assert finding.reason is ReasonCode.CONTINUOUS_COVER_START_MISSING
        assert finding.outcome is CheckOutcome.MISSING_INFORMATION


class TestRegulatoryCap:
    """Policy states 48 months; the (synthetic) cap is 36 months from 2025-01-05 = 2028-01-05."""

    POLICY_48 = 48
    BETWEEN = date(2028, 6, 1)  # past the 36-month cap, before the 48-month policy period
    BEFORE_BOTH = date(2027, 6, 1)
    AFTER_BOTH = date(2029, 2, 1)

    def test_unverified_cap_between_gives_open_condition(self) -> None:
        finding = _evaluate(_term(self.POLICY_48), self.BETWEEN)
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.OPEN_CONDITION,
            ReasonCode.WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE,
        )
        assert finding.rules_applied[0].rule_id is SPECIFIC_CAP
        assert finding.rules_applied[0].status is RuleStatus.APPLIES_NOT_VERIFIED

    def test_unverified_cap_irrelevant_when_both_incomplete(self) -> None:
        finding = _evaluate(_term(self.POLICY_48), self.BEFORE_BOTH)
        assert finding.outcome is CheckOutcome.BLOCKING
        assert finding.rules_applied == ()
        assert finding.details["cap_rule_status"] == RuleStatus.APPLIES_NOT_VERIFIED.value

    def test_unverified_cap_irrelevant_when_both_complete(self) -> None:
        finding = _evaluate(_term(self.POLICY_48), self.AFTER_BOTH)
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.SATISFIED,
            ReasonCode.WAITING_PERIOD_COMPLETE,
        )

    def test_verified_cap_replaces_longer_policy_period(self) -> None:
        rules = make_rule_set(make_rule(SPECIFIC_CAP, verified=True))
        finding = _evaluate(_term(self.POLICY_48), self.BETWEEN, rules)
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.SATISFIED,
            ReasonCode.WAITING_PERIOD_CAPPED_BY_RULE,
        )
        assert finding.rules_applied[0].status is RuleStatus.APPLIES_VERIFIED

    def test_verified_cap_still_blocks_before_cap(self) -> None:
        rules = make_rule_set(make_rule(SPECIFIC_CAP, verified=True))
        finding = _evaluate(_term(self.POLICY_48), self.BEFORE_BOTH, rules)
        assert finding.outcome is CheckOutcome.BLOCKING
        assert finding.rules_applied[0].rule_id is SPECIFIC_CAP

    def test_cap_not_applicable_to_older_policy_period(self) -> None:
        rules = make_rule_set(make_rule(SPECIFIC_CAP, verified=True, cutoff=date(2027, 1, 1)))
        finding = _evaluate(_term(self.POLICY_48), self.BETWEEN, rules)
        assert finding.outcome is CheckOutcome.BLOCKING
        assert finding.details["cap_rule_status"] == RuleStatus.DOES_NOT_APPLY.value

    def test_cap_applicability_unknown_without_policy_period(self) -> None:
        rules = make_rule_set(make_rule(SPECIFIC_CAP, verified=True, cutoff=date(2024, 1, 1)))
        finding = _evaluate(_term(self.POLICY_48), self.BETWEEN, rules, period=None)
        assert finding.outcome is CheckOutcome.OPEN_CONDITION
        assert finding.rules_applied[0].status is RuleStatus.APPLICABILITY_UNKNOWN

    def test_cap_longer_than_policy_is_ignored(self) -> None:
        finding = _evaluate(_term(12), date(2026, 1, 5))
        assert finding.outcome is CheckOutcome.SATISFIED
        assert finding.rules_applied == ()


class TestCoverageBreaks:
    BREAK = Sourced(DateRange(date(2026, 1, 5), date(2026, 2, 4)), policy_page(5))

    def test_break_that_changes_the_answer_is_open(self) -> None:
        # Counting from SINCE, 24 months end 2027-01-05; counting after the break, 2028-02-05.
        finding = _evaluate(_term(), date(2027, 6, 1), breaks=(self.BREAK,))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.OPEN_CONDITION,
            ReasonCode.WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK,
        )
        assert policy_page(5) in finding.sources

    def test_break_that_does_not_change_the_answer(self) -> None:
        finding = _evaluate(_term(), date(2028, 6, 1), breaks=(self.BREAK,))
        assert finding.outcome is CheckOutcome.SATISFIED

    def test_break_before_continuous_cover_start_is_ignored(self) -> None:
        old = Sourced(DateRange(date(2023, 1, 1), date(2023, 2, 1)), policy_page(5))
        finding = _evaluate(_term(), date(2027, 6, 1), breaks=(old,))
        assert finding.outcome is CheckOutcome.SATISFIED


@pytest.mark.parametrize("kind", list(WaitingPeriodKind))
def test_every_kind_has_a_cap_rule(kind: WaitingPeriodKind) -> None:
    term = WaitingPeriodTerm(kind, Duration.months(1), policy_page(1), applies=True)
    assert _evaluate(term, date(2030, 1, 1)).outcome is CheckOutcome.SATISFIED


def test_one_finding_per_term() -> None:
    policy = PolicyFacts(
        continuous_cover_since=sourced(SINCE),
        waiting_periods=(_term(), _term(kind=WaitingPeriodKind.PRE_EXISTING_DISEASE)),
    )
    ctx = context(policy=policy, treatment=TreatmentFacts(date(2026, 3, 10)))
    assert len(WaitingPeriodCheck().evaluate(ctx, make_rule_set())) == 2
