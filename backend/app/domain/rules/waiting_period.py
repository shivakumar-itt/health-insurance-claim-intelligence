"""Rule group 2: waiting periods (initial, specific illness, pre-existing disease).

The policy states each waiting period; a regulatory rule may cap it. The check evaluates every
plausible scenario and is confident only when they all agree:

- Durations: the policy's period; plus the regulatory cap if the cap is shorter. A *verified* cap
  replaces the policy period; an unverified (or unknown-applicability) cap is only a scenario.
- Starts: the continuous-cover start date; plus the day after each recorded renewal break,
  because whether continuity survived a break depends on grace-period wording.

A period that the policy lifts for accidents is met, whatever the dates, if a claim paper shows the
accident.

A period is complete on the first day the duration counted from the start has elapsed.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from types import MappingProxyType
from typing import Final

from app.domain.entities import (
    AppliedRule,
    ClaimContext,
    DetailValue,
    Finding,
    Rule,
    RuleSet,
    WaitingPeriodTerm,
)
from app.domain.enums import (
    CheckOutcome,
    FindingType,
    ReasonCode,
    RuleGroup,
    RuleId,
    RuleStatus,
    WaitingPeriodKind,
)
from app.domain.rules.base import resolve_rule, sourced_finding
from app.domain.value_objects import Duration, Sourced, SourceRef, completed_months

CAP_RULE_BY_KIND: Final[Mapping[WaitingPeriodKind, RuleId]] = MappingProxyType(
    {
        WaitingPeriodKind.INITIAL: RuleId.WAITING_PERIOD_INITIAL_MAX,
        WaitingPeriodKind.SPECIFIC_ILLNESS: RuleId.WAITING_PERIOD_SPECIFIC_ILLNESS_MAX,
        WaitingPeriodKind.PRE_EXISTING_DISEASE: RuleId.WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX,
    }
)
ONE_DAY: Final = timedelta(days=1)


class WaitingPeriodCheck:
    group = RuleGroup.WAITING_PERIOD

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        return tuple(
            self._evaluate(term, context, rules) for term in context.policy.waiting_periods
        )

    def _evaluate(self, term: WaitingPeriodTerm, context: ClaimContext, rules: RuleSet) -> Finding:
        base_details: dict[str, DetailValue] = {
            "kind": term.kind.value,
            "required": term.duration.value,
            "required_unit": term.duration.unit.value,
        }
        ready = _inputs_or_finding(term, context, base_details)
        if isinstance(ready, Finding):
            return ready
        treatment_date, since = ready

        cap, cap_status = resolve_rule(rules, CAP_RULE_BY_KIND[term.kind], context)
        durations = _candidate_durations(term.duration, since.value, cap, cap_status)
        starts, break_sources = _candidate_starts(since.value, treatment_date, context)

        details = {
            **base_details,
            "continuous_cover_since": since.value,
            "treatment_date": treatment_date,
            "completed_months": completed_months(since.value, treatment_date),
            "eligible_from": term.duration.ends_after(since.value),
            "cap": cap.as_duration().value,
            "cap_unit": cap.unit.value,
            "cap_rule_status": cap_status.value,
        }
        sources: tuple[SourceRef | None, ...] = (
            term.source,
            since.source,
            context.treatment.treatment_date_source,
        )
        cap_used = durations == (cap.as_duration(),) and cap.as_duration() != term.duration
        outcome, reason = _decide(treatment_date, durations, starts, cap_used=cap_used)
        applied: tuple[AppliedRule, ...] = ()
        if reason is ReasonCode.WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK:
            sources = (*sources, *break_sources)
        elif cap_used or reason is ReasonCode.WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE:
            applied = (AppliedRule.of(cap, cap_status),)
        return _finding(outcome, reason, sources, applied, details)


def _decide(
    treatment_date: date,
    durations: tuple[Duration, ...],
    starts: tuple[date, ...],
    *,
    cap_used: bool,
) -> tuple[CheckOutcome, ReasonCode]:
    """Complete or not, if every possible duration and start agrees; else the unresolved point that
    matters. The first start is the one without any coverage break."""
    results = {treatment_date >= d.ends_after(s) for d in durations for s in starts}
    if results == {True}:
        return CheckOutcome.SATISFIED, (
            ReasonCode.WAITING_PERIOD_CAPPED_BY_RULE
            if cap_used
            else ReasonCode.WAITING_PERIOD_COMPLETE
        )
    if results == {False}:
        return CheckOutcome.BLOCKING, ReasonCode.WAITING_PERIOD_NOT_COMPLETE
    cap_matters = len({treatment_date >= d.ends_after(starts[0]) for d in durations}) > 1
    return CheckOutcome.OPEN_CONDITION, (
        ReasonCode.WAITING_PERIOD_DEPENDS_ON_UNVERIFIED_RULE
        if cap_matters
        else ReasonCode.WAITING_PERIOD_DEPENDS_ON_COVERAGE_BREAK
    )


def _finding(
    outcome: CheckOutcome,
    reason: ReasonCode,
    sources: tuple[SourceRef | None, ...],
    rules_applied: tuple[AppliedRule, ...] = (),
    details: Mapping[str, DetailValue] | None = None,
) -> Finding:
    return sourced_finding(
        FindingType.WAITING_PERIOD,
        outcome,
        reason,
        sources,
        rules_applied=rules_applied,
        details=details,
    )


def _inputs_or_finding(
    term: WaitingPeriodTerm, context: ClaimContext, details: Mapping[str, DetailValue]
) -> Finding | tuple[date, Sourced[date]]:
    """Return the inputs needed to evaluate an applicable term, or the finding explaining why
    it cannot be evaluated (applicability unknown, not applicable, or an essential fact missing)."""
    treatment_date = context.treatment.treatment_date
    since = context.policy.continuous_cover_since
    if term.applies is None:
        outcome, reason = (
            CheckOutcome.MISSING_INFORMATION,
            ReasonCode.WAITING_PERIOD_APPLICABILITY_UNKNOWN,
        )
    elif not term.applies and term.lifted_by:
        return _finding(
            CheckOutcome.SATISFIED,
            ReasonCode.WAITING_PERIOD_LIFTED_FOR_ACCIDENT,
            (*term.lifted_by, term.source),
            details=details,
        )
    elif not term.applies:
        outcome, reason = CheckOutcome.NOT_APPLICABLE, ReasonCode.WAITING_PERIOD_DOES_NOT_APPLY
    elif treatment_date is None:
        outcome, reason = CheckOutcome.MISSING_INFORMATION, ReasonCode.TREATMENT_DATE_MISSING
    elif since is None:
        outcome, reason = (
            CheckOutcome.MISSING_INFORMATION,
            ReasonCode.CONTINUOUS_COVER_START_MISSING,
        )
    else:
        return treatment_date, since
    return _finding(outcome, reason, (term.source,), details=details)


def _candidate_durations(
    stated: Duration, since: date, cap_rule: Rule, cap_status: RuleStatus
) -> tuple[Duration, ...]:
    if cap_status is RuleStatus.DOES_NOT_APPLY:
        return (stated,)
    cap = cap_rule.as_duration()
    if cap.ends_after(since) >= stated.ends_after(since):
        return (stated,)  # the cap does not shorten this policy's period
    if cap_status is RuleStatus.APPLIES_VERIFIED:
        return (cap,)
    return (stated, cap)  # not verified or applicability unknown: both are possible


def _candidate_starts(
    since: date, treatment_date: date, context: ClaimContext
) -> tuple[tuple[date, ...], tuple[SourceRef, ...]]:
    relevant = [
        gap for gap in context.policy.coverage_breaks if since <= gap.value.end < treatment_date
    ]
    starts = (since, *(gap.value.end + ONE_DAY for gap in relevant))
    return starts, tuple(gap.source for gap in relevant)
