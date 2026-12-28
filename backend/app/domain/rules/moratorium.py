"""Rule group 3: moratorium.

After the regulatory moratorium period of continuous cover, a claim cannot be contested for
non-disclosure or misrepresentation, except for established fraud. The check runs only when
non-disclosure is in question (a pre-claim concern, or a post-claim rejection on that basis).
"""

from __future__ import annotations

from app.domain.entities import AppliedRule, ClaimContext, DetailValue, Finding, RuleSet
from app.domain.enums import CheckOutcome, FindingType, ReasonCode, RuleGroup, RuleId, RuleStatus
from app.domain.rules.base import resolve_rule, sourced_finding
from app.domain.value_objects import completed_months


class MoratoriumCheck:
    group = RuleGroup.MORATORIUM

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        treatment = context.treatment
        if not treatment.non_disclosure_concern:
            return ()
        since = context.policy.continuous_cover_since
        reference_date = treatment.treatment_date
        if since is None or reference_date is None:
            reason = (
                ReasonCode.CONTINUOUS_COVER_START_MISSING
                if since is None
                else ReasonCode.TREATMENT_DATE_MISSING
            )
            return (Finding(FindingType.MORATORIUM, CheckOutcome.MISSING_INFORMATION, reason),)

        rule, status = resolve_rule(rules, RuleId.MORATORIUM_PERIOD, context)
        required = rule.as_duration()
        completed = completed_months(since.value, reference_date)
        reached = reference_date >= required.ends_after(since.value)
        details: dict[str, DetailValue] = {
            "continuous_cover_since": since.value,
            "reference_date": reference_date,
            "completed_months": completed,
            "moratorium": required.value,
            "moratorium_unit": required.unit.value,
            "rule_status": status.value,
        }
        sources = (since.source, context.policy.moratorium_clause, treatment.treatment_date_source)
        outcome, reason = _decide(status, reached=reached, fraud_alleged=treatment.fraud_alleged)
        applied = (
            () if reason is ReasonCode.RULE_DOES_NOT_APPLY else (AppliedRule.of(rule, status),)
        )
        return (
            sourced_finding(
                FindingType.MORATORIUM,
                outcome,
                reason,
                sources,
                rules_applied=applied,
                details=details,
            ),
        )


def _decide(
    status: RuleStatus, *, reached: bool, fraud_alleged: bool
) -> tuple[CheckOutcome, ReasonCode]:
    if fraud_alleged:
        return CheckOutcome.OPEN_CONDITION, ReasonCode.MORATORIUM_FRAUD_EXCEPTION
    if status is RuleStatus.DOES_NOT_APPLY:
        return CheckOutcome.OPEN_CONDITION, ReasonCode.RULE_DOES_NOT_APPLY
    if not reached:
        return CheckOutcome.OPEN_CONDITION, ReasonCode.MORATORIUM_NOT_REACHED
    if status is RuleStatus.APPLIES_VERIFIED:
        return CheckOutcome.SATISFIED, ReasonCode.MORATORIUM_REACHED
    if status is RuleStatus.APPLICABILITY_UNKNOWN:
        return CheckOutcome.OPEN_CONDITION, ReasonCode.RULE_APPLICABILITY_UNKNOWN
    return CheckOutcome.OPEN_CONDITION, ReasonCode.RULE_NOT_VERIFIED
