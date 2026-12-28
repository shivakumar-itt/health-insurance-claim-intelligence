from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.errors import InvalidInputError
from app.domain.entities import (
    ExclusionTerm,
    Finding,
    LimitTerms,
    NonPayableCharge,
    PolicyFacts,
    RuleSet,
    TreatmentFacts,
)
from app.domain.enums import (
    CheckOutcome,
    DocumentType,
    FindingType,
    ReasonCode,
    RuleId,
    RuleStatus,
)
from app.domain.rules.engine import estimate_payable
from app.domain.rules.exclusions_limits import ExclusionsLimitsCheck
from app.domain.value_objects import Money, Percentage, Sourced, SourceRef
from tests.unit.domain.builders import context, make_rule, make_rule_set, policy_page

BILL = SourceRef.document_page(DocumentType.HOSPITAL_BILL, 2)


def _run(
    limits: LimitTerms | None = None,
    treatment: TreatmentFacts | None = None,
    exclusions: tuple[ExclusionTerm, ...] = (),
    rules: RuleSet | None = None,
) -> tuple[Finding, ...]:
    policy = PolicyFacts(limits=limits or LimitTerms(), exclusions=exclusions)
    return ExclusionsLimitsCheck().evaluate(
        context(policy=policy, treatment=treatment or TreatmentFacts()), rules or make_rule_set()
    )


def _money(amount: int) -> Sourced[Money]:
    return Sourced(Money.of(amount), policy_page(7))


def _by_type(findings: tuple[Finding, ...], finding_type: FindingType) -> Finding:
    (finding,) = (f for f in findings if f.finding_type is finding_type)
    return finding


class TestExclusions:
    def test_matched_exclusion_blocks(self) -> None:
        (finding,) = _run(exclusions=(ExclusionTerm(policy_page(15), True, "Cosmetic"),))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.BLOCKING,
            ReasonCode.EXCLUSION_APPLIES,
        )
        assert finding.sources == (policy_page(15),)

    def test_unclear_exclusion_is_open(self) -> None:
        (finding,) = _run(exclusions=(ExclusionTerm(policy_page(15), None),))
        assert finding.outcome is CheckOutcome.OPEN_CONDITION

    def test_unmatched_exclusion_is_not_reported(self) -> None:
        assert _run(exclusions=(ExclusionTerm(policy_page(15), False),)) == ()


class TestDeductionPipeline:
    def test_full_pipeline_in_documented_order(self) -> None:
        treatment = TreatmentFacts(
            claim_amount=Money.of(100_000),
            room_rent_per_day=Money.of(6_000),
            stay_days=3,
            non_payable_charges=(NonPayableCharge(Money.of(2_000), BILL, policy_page(30)),),
        )
        limits = LimitTerms(
            sum_insured_remaining=_money(50_000),
            sub_limit=_money(60_000),
            room_rent_limit_per_day=_money(4_000),
            co_payment=Sourced(Percentage(Decimal(10)), policy_page(8)),
        )
        findings = _run(limits, treatment)
        deductions = [(f.finding_type, f.deduction) for f in findings]
        # 100000 -2000 = 98000; -6000 room rent = 92000; sub-limit 60000 -> -32000;
        # co-pay 10% of 60000 = -6000 -> 54000; remaining SI 50000 -> -4000.
        assert deductions == [
            (FindingType.NON_PAYABLE_ITEMS, Money.of(2_000)),
            (FindingType.ROOM_RENT, Money.of(6_000)),
            (FindingType.SUB_LIMIT, Money.of(32_000)),
            (FindingType.CO_PAYMENT, Money.of(6_000)),
            (FindingType.SUM_INSURED, Money.of(4_000)),
        ]
        estimate = estimate_payable(treatment.claim_amount, findings)
        assert estimate is not None
        assert estimate.payable == Money.of(50_000)
        assert estimate.deductions_total == Money.of(50_000)
        assert all(f.outcome is CheckOutcome.SATISFIED for f in findings)

    def test_deduction_never_exceeds_what_is_payable(self) -> None:
        treatment = TreatmentFacts(
            claim_amount=Money.of(1_000),
            non_payable_charges=(NonPayableCharge(Money.of(5_000), BILL, policy_page(30)),),
        )
        (finding,) = _run(treatment=treatment)
        assert finding.deduction == Money.of(1_000)
        assert BILL in finding.sources
        assert policy_page(30) in finding.sources

    def test_within_sum_insured_has_no_deduction(self) -> None:
        findings = _run(
            LimitTerms(sum_insured_remaining=_money(500_000)),
            TreatmentFacts(claim_amount=Money.of(60_000)),
        )
        finding = _by_type(findings, FindingType.SUM_INSURED)
        assert finding.reason is ReasonCode.WITHIN_SUM_INSURED
        assert finding.deduction is None

    def test_zero_co_payment_is_ignored(self) -> None:
        limits = LimitTerms(co_payment=Sourced(Percentage(Decimal(0)), policy_page(8)))
        assert _run(limits, TreatmentFacts(claim_amount=Money.of(1_000))) == ()

    def test_room_rent_within_limit_has_no_finding(self) -> None:
        treatment = TreatmentFacts(
            claim_amount=Money.of(10_000), room_rent_per_day=Money.of(3_000), stay_days=2
        )
        assert _run(LimitTerms(room_rent_limit_per_day=_money(4_000)), treatment) == ()


class TestRoomRentProportionateDeduction:
    TREATMENT = TreatmentFacts(
        claim_amount=Money.of(100_000), room_rent_per_day=Money.of(6_000), stay_days=3
    )
    LIMITS = LimitTerms(
        room_rent_limit_per_day=_money(4_000), proportionate_deduction_clause=policy_page(9)
    )

    def test_is_open_and_cites_the_unverified_rule(self) -> None:
        (finding,) = _run(self.LIMITS, self.TREATMENT)
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.OPEN_CONDITION,
            ReasonCode.ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE,
        )
        assert finding.deduction == Money.of(6_000)  # the certain minimum
        assert finding.rules_applied[0].rule_id is RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES
        assert finding.rules_applied[0].status is RuleStatus.APPLIES_NOT_VERIFIED
        assert finding.sources == (policy_page(7), policy_page(9))
        assert "Pharmacy" in str(finding.details["exempt_categories"])

    def test_missing_room_rent_details_is_not_assessable(self) -> None:
        (finding,) = _run(self.LIMITS, TreatmentFacts(claim_amount=Money.of(10_000)))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.NOT_ASSESSABLE,
            ReasonCode.ROOM_RENT_DETAILS_MISSING,
        )


class TestSumInsuredAndMissingAmount:
    def test_exhausted_sum_insured_blocks_even_without_amount(self) -> None:
        (finding,) = _run(LimitTerms(sum_insured_remaining=_money(0)))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.BLOCKING,
            ReasonCode.SUM_INSURED_EXHAUSTED,
        )

    def test_missing_claim_amount_with_limits_is_not_assessable(self) -> None:
        (finding,) = _run(LimitTerms(sub_limit=_money(10_000)))
        assert (finding.outcome, finding.reason) == (
            CheckOutcome.NOT_ASSESSABLE,
            ReasonCode.CLAIM_AMOUNT_MISSING,
        )

    def test_nothing_to_check(self) -> None:
        assert _run() == ()

    def test_amount_without_limits_gives_full_payable(self) -> None:
        estimate = estimate_payable(Money.of(5_000), _run(treatment=TreatmentFacts()))
        assert estimate is not None
        assert estimate.payable == Money.of(5_000)
        assert estimate_payable(None, ()) is None


def test_verified_proportionate_rule_still_open_because_amount_is_a_minimum() -> None:
    rules = make_rule_set(
        make_rule(RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES, verified=True)
    )
    (finding,) = _run(
        TestRoomRentProportionateDeduction.LIMITS,
        TestRoomRentProportionateDeduction.TREATMENT,
        rules=rules,
    )
    assert finding.outcome is CheckOutcome.OPEN_CONDITION
    assert finding.rules_applied[0].status is RuleStatus.APPLIES_VERIFIED


def test_negative_length_of_stay_is_rejected() -> None:
    with pytest.raises(InvalidInputError, match="Length of stay"):
        TreatmentFacts(stay_days=-1)
