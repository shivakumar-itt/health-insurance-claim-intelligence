"""The rules engine: runs each rule group in order and applies the result rules.

Extending: implement ``RuleCheck`` (see ``base.py``) and add it to ``default_checks`` (or pass a
custom sequence). Regulatory numbers come from the injected ``RuleSet``, never from code.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.domain.entities import ClaimContext, Finding, PayableEstimate, RuleEvaluation, RuleSet
from app.domain.enums import CaseStage
from app.domain.rules.base import RuleCheck
from app.domain.rules.cross_document import CrossDocumentCheck, MatchingThresholds
from app.domain.rules.exclusions_limits import ExclusionsLimitsCheck
from app.domain.rules.moratorium import MoratoriumCheck
from app.domain.rules.policy_status import PolicyStatusCheck
from app.domain.rules.result_rules import decide_likelihood
from app.domain.rules.waiting_period import WaitingPeriodCheck
from app.domain.value_objects import Money


def default_checks(thresholds: MatchingThresholds) -> tuple[RuleCheck, ...]:
    """Rule groups in evaluation (and report) order."""
    return (
        PolicyStatusCheck(),
        WaitingPeriodCheck(),
        MoratoriumCheck(),
        ExclusionsLimitsCheck(),
        CrossDocumentCheck(thresholds),
    )


class RulesEngine:
    def __init__(self, checks: Sequence[RuleCheck]) -> None:
        self._checks = tuple(checks)

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> RuleEvaluation:
        findings = tuple(
            finding for check in self._checks for finding in check.evaluate(context, rules)
        )
        return RuleEvaluation(
            findings=findings,
            likelihood=(
                decide_likelihood(findings) if context.stage is CaseStage.PRE_CLAIM else None
            ),
            payable_estimate=estimate_payable(context.treatment.claim_amount, findings),
        )


def estimate_payable(claimed: Money | None, findings: Sequence[Finding]) -> PayableEstimate | None:
    """Claimed minus every code-calculated deduction (deductions are already capped in order)."""
    if claimed is None:
        return None
    total = sum((f.deduction for f in findings if f.deduction is not None), Money.zero())
    return PayableEstimate(
        claimed=claimed, deductions_total=total, payable=claimed.minus_floor_zero(total)
    )
