"""Shared building blocks for rule checks."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Final, Protocol

from app.domain.entities import (
    SOURCE_REQUIRED_OUTCOMES,
    AppliedRule,
    ClaimContext,
    DetailValue,
    Finding,
    Rule,
    RuleSet,
)
from app.domain.enums import CheckOutcome, FindingType, ReasonCode, RuleGroup, RuleId, RuleStatus
from app.domain.value_objects import SourceRef

# Most severe first. Used to aggregate several outcomes into one.
OUTCOME_SEVERITY: Final[tuple[CheckOutcome, ...]] = (
    CheckOutcome.BLOCKING,
    CheckOutcome.MISSING_INFORMATION,
    CheckOutcome.OPEN_CONDITION,
    CheckOutcome.SATISFIED,
    CheckOutcome.NOT_ASSESSABLE,
    CheckOutcome.NOT_APPLICABLE,
)
ORIGINAL_OUTCOME_KEY: Final = "original_outcome"


class RuleCheck(Protocol):
    """One rule group. Add a new group by implementing this and registering it in the engine."""

    @property
    def group(self) -> RuleGroup: ...

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]: ...


def most_severe(outcomes: Iterable[CheckOutcome]) -> CheckOutcome | None:
    present = set(outcomes)
    return next((outcome for outcome in OUTCOME_SEVERITY if outcome in present), None)


def resolve_rule(rules: RuleSet, rule_id: RuleId, context: ClaimContext) -> tuple[Rule, RuleStatus]:
    rule = rules.get(rule_id)
    return rule, rule.status_for(context.stage, context.policy_period_start)


def sourced_finding(
    finding_type: FindingType,
    outcome: CheckOutcome,
    reason: ReasonCode,
    sources: Iterable[SourceRef | None],
    *,
    rules_applied: tuple[AppliedRule, ...] = (),
    details: Mapping[str, DetailValue] | None = None,
) -> Finding:
    """Build a finding; if it needs evidence but none is available, mark it NOT_ASSESSABLE.

    This is the domain half of "every finding cites a source, or is marked not assessable".
    """
    cited = tuple(dict.fromkeys(source for source in sources if source is not None))
    merged = dict(details or {})
    if outcome in SOURCE_REQUIRED_OUTCOMES and not cited:
        merged[ORIGINAL_OUTCOME_KEY] = outcome.value
        outcome = CheckOutcome.NOT_ASSESSABLE
        rules_applied = ()
    return Finding(
        finding_type=finding_type,
        outcome=outcome,
        reason=reason,
        sources=cited,
        rules_applied=rules_applied,
        details=merged,
    )
