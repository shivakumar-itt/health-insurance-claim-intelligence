"""Rule group 1: policy status - treatment date within an active policy period; renewal breaks
and ported cover are recorded."""

from __future__ import annotations

from app.domain.entities import ClaimContext, Finding, RuleSet
from app.domain.enums import CheckOutcome, FindingType, ReasonCode, RuleGroup
from app.domain.rules.base import sourced_finding


class PolicyStatusCheck:
    group = RuleGroup.POLICY_STATUS

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        del rules  # no regulatory rule is needed for this group
        return (self._active_on_treatment_date(context), *self._continuity(context))

    @staticmethod
    def _active_on_treatment_date(context: ClaimContext) -> Finding:
        treatment = context.treatment
        period = context.policy.policy_period
        if treatment.treatment_date is None:
            return Finding(
                FindingType.POLICY_STATUS,
                CheckOutcome.MISSING_INFORMATION,
                ReasonCode.TREATMENT_DATE_MISSING,
            )
        if period is None:
            return Finding(
                FindingType.POLICY_STATUS,
                CheckOutcome.MISSING_INFORMATION,
                ReasonCode.POLICY_PERIOD_MISSING,
            )
        day, active = treatment.treatment_date, period.value
        details = {"treatment_date": day, "policy_start": active.start, "policy_end": active.end}
        if active.contains(day):
            outcome, reason = CheckOutcome.SATISFIED, ReasonCode.POLICY_ACTIVE_ON_TREATMENT_DATE
        elif day < active.start:
            outcome, reason = CheckOutcome.BLOCKING, ReasonCode.TREATMENT_BEFORE_POLICY_START
        else:
            # The current period ends before treatment: a renewal may still cover it.
            outcome, reason = CheckOutcome.OPEN_CONDITION, ReasonCode.TREATMENT_AFTER_POLICY_END
        return sourced_finding(
            FindingType.POLICY_STATUS,
            outcome,
            reason,
            (period.source, treatment.treatment_date_source),
            details=details,
        )

    @staticmethod
    def _continuity(context: ClaimContext) -> tuple[Finding, ...]:
        policy = context.policy
        findings = [
            # Whether continuity survives a break depends on grace-period wording: needs attention.
            sourced_finding(
                FindingType.COVERAGE_CONTINUITY,
                CheckOutcome.OPEN_CONDITION,
                ReasonCode.COVERAGE_BREAK_RECORDED,
                (gap.source,),
                details={"break_start": gap.value.start, "break_end": gap.value.end},
            )
            for gap in policy.coverage_breaks
        ]
        ported = policy.ported_from_previous_insurer
        if ported is not None and ported.value:
            findings.append(
                sourced_finding(
                    FindingType.COVERAGE_CONTINUITY,
                    CheckOutcome.SATISFIED,
                    ReasonCode.PORTED_COVERAGE_RECORDED,
                    (ported.source,),
                )
            )
        return tuple(findings)
