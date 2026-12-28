"""Guidance selection: every set condition must hold; stage filter; config order; no duplicates."""

from __future__ import annotations

from app.domain.analysis_config import (
    GuidanceCondition,
    GuidanceFacts,
    GuidanceItem,
    GuidanceRule,
    select_guidance,
)
from app.domain.entities import Finding
from app.domain.enums import (
    CaseStage,
    CheckOutcome,
    FindingType,
    Likelihood,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
)
from app.domain.value_objects import Money
from tests.unit.domain.builders import policy_page

ITEM_A = GuidanceItem("A", "Item A")
ITEM_B = GuidanceItem("B", "Item B")
PRE = frozenset({CaseStage.PRE_CLAIM})
POST = frozenset({CaseStage.POST_CLAIM})


def _facts(*findings: Finding, **changes: object) -> GuidanceFacts:
    base: dict[str, object] = {
        "stage": CaseStage.PRE_CLAIM,
        "result": Likelihood.UNCERTAIN,
        "findings": findings,
        "missing_documents": False,
    }
    base.update(changes)
    return GuidanceFacts(**base)  # type: ignore[arg-type]


def _blocked_waiting() -> Finding:
    return Finding(
        FindingType.WAITING_PERIOD,
        CheckOutcome.BLOCKING,
        ReasonCode.WAITING_PERIOD_NOT_COMPLETE,
        (policy_page(2),),
    )


def test_unconditional_rule_applies_to_its_stages_only() -> None:
    rules = [GuidanceRule(ITEM_A, PRE)]
    assert select_guidance(rules, _facts()) == (ITEM_A,)
    assert select_guidance(rules, _facts(stage=CaseStage.POST_CLAIM)) == ()


def test_result_condition() -> None:
    rule = GuidanceRule(ITEM_A, PRE, GuidanceCondition(results=frozenset({Likelihood.UNLIKELY})))
    assert select_guidance([rule], _facts()) == ()
    assert select_guidance([rule], _facts(result=Likelihood.UNLIKELY)) == (ITEM_A,)


def test_reason_condition_narrowed_by_outcome() -> None:
    reasons = frozenset({ReasonCode.WAITING_PERIOD_NOT_COMPLETE})
    any_outcome = GuidanceRule(ITEM_A, PRE, GuidanceCondition(reasons=reasons))
    only_open = GuidanceRule(
        ITEM_B,
        PRE,
        GuidanceCondition(reasons=reasons, outcomes=frozenset({CheckOutcome.OPEN_CONDITION})),
    )
    assert select_guidance([any_outcome, only_open], _facts(_blocked_waiting())) == (ITEM_A,)


def test_deduction_and_missing_documents_conditions() -> None:
    deduction = GuidanceRule(ITEM_A, PRE, GuidanceCondition(has_deduction=True))
    missing = GuidanceRule(ITEM_B, PRE, GuidanceCondition(missing_documents=True))
    deducted = Finding(
        FindingType.CO_PAYMENT,
        CheckOutcome.SATISFIED,
        ReasonCode.CO_PAYMENT_APPLIES,
        (policy_page(1),),
        deduction=Money.of(100),
    )
    assert select_guidance([deduction, missing], _facts()) == ()
    assert select_guidance([deduction, missing], _facts(deducted, missing_documents=True)) == (
        ITEM_A,
        ITEM_B,
    )


def test_all_conditions_must_hold() -> None:
    rule = GuidanceRule(
        ITEM_A,
        POST,
        GuidanceCondition(
            results=frozenset({PostClaimResult.CANNOT_ASSESS}),
            unverified_bases=frozenset({RejectionBasis.WAITING_PERIOD}),
        ),
    )
    facts = _facts(stage=CaseStage.POST_CLAIM, result=PostClaimResult.CANNOT_ASSESS)
    assert select_guidance([rule], facts) == ()
    with_basis = _facts(
        stage=CaseStage.POST_CLAIM,
        result=PostClaimResult.CANNOT_ASSESS,
        unverified_bases=frozenset({RejectionBasis.WAITING_PERIOD}),
    )
    assert select_guidance([rule], with_basis) == (ITEM_A,)


def test_same_item_from_two_rules_appears_once_in_config_order() -> None:
    rules = [GuidanceRule(ITEM_B, PRE), GuidanceRule(ITEM_A, PRE), GuidanceRule(ITEM_B, PRE)]
    assert select_guidance(rules, _facts()) == (ITEM_B, ITEM_A)
