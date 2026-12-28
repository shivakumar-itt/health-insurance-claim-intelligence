"""Finding invariants: evidence is required; confident outcomes never use unverified rules."""

from __future__ import annotations

import pytest

from app.core.errors import DomainInvariantError
from app.domain.entities import AppliedRule, Finding
from app.domain.enums import CheckOutcome, FindingType, ReasonCode, RuleId, RuleStatus
from app.domain.rules.base import ORIGINAL_OUTCOME_KEY, most_severe, sourced_finding
from tests.unit.domain.builders import policy_page

UNVERIFIED = AppliedRule(RuleId.MORATORIUM_PERIOD, RuleStatus.APPLIES_NOT_VERIFIED)
VERIFIED = AppliedRule(RuleId.MORATORIUM_PERIOD, RuleStatus.APPLIES_VERIFIED)
ANY_TYPE, ANY_REASON = FindingType.MORATORIUM, ReasonCode.MORATORIUM_REACHED


@pytest.mark.parametrize(
    "outcome",
    [CheckOutcome.SATISFIED, CheckOutcome.BLOCKING, CheckOutcome.OPEN_CONDITION],
)
def test_conclusions_need_a_source(outcome: CheckOutcome) -> None:
    with pytest.raises(DomainInvariantError, match="no source"):
        Finding(ANY_TYPE, outcome, ANY_REASON)


@pytest.mark.parametrize(
    "outcome",
    [
        CheckOutcome.MISSING_INFORMATION,
        CheckOutcome.NOT_ASSESSABLE,
        CheckOutcome.NOT_APPLICABLE,
    ],
)
def test_non_conclusions_may_have_no_source(outcome: CheckOutcome) -> None:
    assert Finding(ANY_TYPE, outcome, ANY_REASON).sources == ()


@pytest.mark.parametrize("outcome", [CheckOutcome.SATISFIED, CheckOutcome.BLOCKING])
def test_confident_outcome_cannot_use_unverified_rule(outcome: CheckOutcome) -> None:
    with pytest.raises(DomainInvariantError, match="unverified"):
        Finding(ANY_TYPE, outcome, ANY_REASON, (policy_page(1),), (UNVERIFIED,))


def test_confident_outcome_can_use_verified_rule() -> None:
    finding = Finding(ANY_TYPE, CheckOutcome.SATISFIED, ANY_REASON, (policy_page(1),), (VERIFIED,))
    assert finding.rules_applied == (VERIFIED,)


def test_open_condition_may_cite_unverified_rule() -> None:
    finding = Finding(
        ANY_TYPE, CheckOutcome.OPEN_CONDITION, ANY_REASON, (policy_page(1),), (UNVERIFIED,)
    )
    assert finding.rules_applied == (UNVERIFIED,)


def test_sourced_finding_marks_unsourced_conclusion_not_assessable() -> None:
    finding = sourced_finding(
        ANY_TYPE, CheckOutcome.BLOCKING, ANY_REASON, (None,), rules_applied=(UNVERIFIED,)
    )
    assert finding.outcome is CheckOutcome.NOT_ASSESSABLE
    assert finding.details[ORIGINAL_OUTCOME_KEY] == CheckOutcome.BLOCKING.value
    assert finding.rules_applied == ()


def test_sourced_finding_deduplicates_sources_in_order() -> None:
    finding = sourced_finding(
        ANY_TYPE,
        CheckOutcome.SATISFIED,
        ANY_REASON,
        (policy_page(2), None, policy_page(1), policy_page(2)),
    )
    assert finding.sources == (policy_page(2), policy_page(1))


def test_most_severe_ordering() -> None:
    assert most_severe([]) is None
    assert (
        most_severe([CheckOutcome.SATISFIED, CheckOutcome.OPEN_CONDITION])
        is CheckOutcome.OPEN_CONDITION
    )
    assert (
        most_severe([CheckOutcome.MISSING_INFORMATION, CheckOutcome.BLOCKING])
        is CheckOutcome.BLOCKING
    )
