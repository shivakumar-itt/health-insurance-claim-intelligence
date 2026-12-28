"""Rule group 4: exclusions and limits.

Exclusions: a matched exclusion blocks the claim; an unclear match is an open condition.

Limits produce deductions. They are applied in a fixed order (``DEDUCTION_STEPS``) to a running
payable amount, and each deduction is capped at what is still payable, so the deductions always
add up to (claimed - payable):

1. non-payable items listed by the policy
2. room-rent excess  ((charged per day - limit per day) x days)
3. treatment sub-limit
4. co-payment
5. remaining sum insured

Policy wordings can order these differently; the order is a documented assumption and the
payable figure is always presented as an estimate.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from app.domain.entities import (
    AppliedRule,
    ClaimContext,
    DetailValue,
    Finding,
    LimitTerms,
    RuleSet,
)
from app.domain.enums import CheckOutcome, FindingType, ReasonCode, RuleGroup, RuleId
from app.domain.rules.base import resolve_rule, sourced_finding
from app.domain.value_objects import Money, SourceRef

CATEGORY_SEPARATOR: Final = "; "


@dataclass(frozen=True, slots=True)
class Deduction:
    """A deduction step's proposal, before it is capped at the remaining payable amount."""

    finding_type: FindingType
    reason: ReasonCode
    amount: Money
    sources: tuple[SourceRef | None, ...]
    outcome: CheckOutcome = CheckOutcome.SATISFIED
    rules_applied: tuple[AppliedRule, ...] = ()
    details: dict[str, DetailValue] = field(default_factory=dict)


# A step sees the amount still payable and returns a deduction, an informational finding
# (e.g. "could not assess"), or None when it does not apply.
DeductionStep = Callable[[Money, ClaimContext, RuleSet], Deduction | Finding | None]


class ExclusionsLimitsCheck:
    group = RuleGroup.EXCLUSIONS_LIMITS

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        return (*_exclusions(context), *_limits(context, rules))


def _exclusions(context: ClaimContext) -> list[Finding]:
    findings: list[Finding] = []
    for term in context.policy.exclusions:
        if term.applies is None:
            outcome, reason = CheckOutcome.OPEN_CONDITION, ReasonCode.EXCLUSION_MAY_APPLY
        elif term.applies:
            outcome, reason = CheckOutcome.BLOCKING, ReasonCode.EXCLUSION_APPLIES
        else:
            continue
        findings.append(
            sourced_finding(
                FindingType.EXCLUSION,
                outcome,
                reason,
                (term.source,),
                details={"exclusion": term.label},
            )
        )
    return findings


def _limits(context: ClaimContext, rules: RuleSet) -> list[Finding]:
    limits, treatment = context.policy.limits, context.treatment
    remaining = limits.sum_insured_remaining
    if remaining is not None and remaining.value.is_zero():
        return [
            sourced_finding(
                FindingType.SUM_INSURED,
                CheckOutcome.BLOCKING,
                ReasonCode.SUM_INSURED_EXHAUSTED,
                (remaining.source,),
            )
        ]
    if treatment.claim_amount is None:
        if _has_any_limit(limits) or treatment.non_payable_charges:
            return [
                Finding(
                    FindingType.PAYABLE_ESTIMATE,
                    CheckOutcome.NOT_ASSESSABLE,
                    ReasonCode.CLAIM_AMOUNT_MISSING,
                )
            ]
        return []

    findings: list[Finding] = []
    payable = treatment.claim_amount
    for step in DEDUCTION_STEPS:
        proposal = step(payable, context, rules)
        if proposal is None:
            continue
        if isinstance(proposal, Finding):
            findings.append(proposal)
            continue
        applied = min(proposal.amount, payable)
        payable = payable.minus_floor_zero(applied)
        findings.append(_to_finding(proposal, applied))
    return findings


def _to_finding(proposal: Deduction, applied: Money) -> Finding:
    finding = sourced_finding(
        proposal.finding_type,
        proposal.outcome,
        proposal.reason,
        proposal.sources,
        rules_applied=proposal.rules_applied,
        details=proposal.details,
    )
    if finding.outcome is CheckOutcome.NOT_ASSESSABLE or applied.is_zero():
        return finding
    return Finding(
        finding_type=finding.finding_type,
        outcome=finding.outcome,
        reason=finding.reason,
        sources=finding.sources,
        rules_applied=finding.rules_applied,
        deduction=applied,
        details=finding.details,
    )


def _has_any_limit(limits: LimitTerms) -> bool:
    return any(
        value is not None
        for value in (
            limits.sum_insured_remaining,
            limits.sub_limit,
            limits.room_rent_limit_per_day,
            limits.co_payment,
        )
    )


# ---------------------------------------------------------------- steps


def _non_payable_items(payable: Money, context: ClaimContext, rules: RuleSet) -> Deduction | None:
    del payable, rules
    charges = context.treatment.non_payable_charges
    if not charges:
        return None
    total = sum((charge.amount for charge in charges), Money.zero())
    sources = tuple(
        source for charge in charges for source in (charge.bill_source, charge.policy_source)
    )
    return Deduction(
        FindingType.NON_PAYABLE_ITEMS,
        ReasonCode.NON_PAYABLE_ITEMS_PRESENT,
        total,
        sources,
        details={"item_count": len(charges)},
    )


def _room_rent(payable: Money, context: ClaimContext, rules: RuleSet) -> Deduction | Finding | None:
    del payable
    limits, treatment = context.policy.limits, context.treatment
    limit = limits.room_rent_limit_per_day
    if limit is None:
        return None
    charged, days = treatment.room_rent_per_day, treatment.stay_days
    if charged is None or days is None:
        return Finding(
            FindingType.ROOM_RENT,
            CheckOutcome.NOT_ASSESSABLE,
            ReasonCode.ROOM_RENT_DETAILS_MISSING,
            sources=(limit.source,),
        )
    if charged <= limit.value:
        return None
    excess = charged.minus_floor_zero(limit.value).times(Decimal(days))
    details: dict[str, DetailValue] = {
        "limit_per_day": limit.value.amount,
        "charged_per_day": charged.amount,
        "days": days,
    }
    clause = limits.proportionate_deduction_clause
    if clause is None:
        return Deduction(
            FindingType.ROOM_RENT,
            ReasonCode.ROOM_RENT_EXCEEDS_LIMIT,
            excess,
            (limit.source,),
            details=details,
        )
    # The policy also reduces associated charges proportionately: the excess is a minimum.
    rule, status = resolve_rule(rules, RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES, context)
    details["exempt_categories"] = CATEGORY_SEPARATOR.join(rule.as_categories())
    details["exempt_categories_rule_status"] = status.value
    return Deduction(
        FindingType.ROOM_RENT,
        ReasonCode.ROOM_RENT_PROPORTIONATE_DEDUCTION_POSSIBLE,
        excess,
        (limit.source, clause),
        outcome=CheckOutcome.OPEN_CONDITION,
        rules_applied=(AppliedRule.of(rule, status),),
        details=details,
    )


def _sub_limit(payable: Money, context: ClaimContext, rules: RuleSet) -> Deduction | None:
    del rules
    sub_limit = context.policy.limits.sub_limit
    if sub_limit is None or payable <= sub_limit.value:
        return None
    return Deduction(
        FindingType.SUB_LIMIT,
        ReasonCode.SUB_LIMIT_EXCEEDED,
        payable.minus_floor_zero(sub_limit.value),
        (sub_limit.source,),
        details={"sub_limit": sub_limit.value.amount},
    )


def _co_payment(payable: Money, context: ClaimContext, rules: RuleSet) -> Deduction | None:
    del rules
    co_payment = context.policy.limits.co_payment
    if co_payment is None or co_payment.value.value == 0:
        return None
    return Deduction(
        FindingType.CO_PAYMENT,
        ReasonCode.CO_PAYMENT_APPLIES,
        payable.percent(co_payment.value),
        (co_payment.source,),
        details={"co_payment_percent": co_payment.value.value},
    )


def _sum_insured(payable: Money, context: ClaimContext, rules: RuleSet) -> Deduction | None:
    del rules
    remaining = context.policy.limits.sum_insured_remaining
    if remaining is None:
        return None
    details: dict[str, DetailValue] = {"sum_insured_remaining": remaining.value.amount}
    if payable <= remaining.value:
        return Deduction(
            FindingType.SUM_INSURED,
            ReasonCode.WITHIN_SUM_INSURED,
            Money.zero(),
            (remaining.source,),
            details=details,
        )
    return Deduction(
        FindingType.SUM_INSURED,
        ReasonCode.AMOUNT_EXCEEDS_SUM_INSURED,
        payable.minus_floor_zero(remaining.value),
        (remaining.source,),
        details=details,
    )


DEDUCTION_STEPS: Final[tuple[DeductionStep, ...]] = (
    _non_payable_items,
    _room_rent,
    _sub_limit,
    _co_payment,
    _sum_insured,
)
