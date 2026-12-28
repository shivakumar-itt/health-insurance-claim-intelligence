from __future__ import annotations

from datetime import date

import pytest

from app.domain.entities import PolicyFacts, TreatmentFacts
from app.domain.enums import CheckOutcome, DocumentType, FindingType, ReasonCode
from app.domain.rules.policy_status import PolicyStatusCheck
from app.domain.value_objects import DateRange, Sourced, SourceRef
from tests.unit.domain.builders import active_policy, context, make_rule_set, policy_page

RULES = make_rule_set()
PERIOD = active_policy(date(2026, 1, 1), date(2026, 12, 31), page=2)


def _evaluate(policy: PolicyFacts, treatment: TreatmentFacts) -> list[tuple[str, str]]:
    findings = PolicyStatusCheck().evaluate(context(policy=policy, treatment=treatment), RULES)
    return [(f.outcome.value, f.reason.value) for f in findings]


@pytest.mark.parametrize(
    ("treatment_date", "outcome", "reason"),
    [
        (date(2026, 1, 1), CheckOutcome.SATISFIED, ReasonCode.POLICY_ACTIVE_ON_TREATMENT_DATE),
        (date(2026, 12, 31), CheckOutcome.SATISFIED, ReasonCode.POLICY_ACTIVE_ON_TREATMENT_DATE),
        (date(2025, 12, 31), CheckOutcome.BLOCKING, ReasonCode.TREATMENT_BEFORE_POLICY_START),
        (date(2027, 1, 1), CheckOutcome.OPEN_CONDITION, ReasonCode.TREATMENT_AFTER_POLICY_END),
    ],
)
def test_treatment_date_against_policy_period(
    treatment_date: date, outcome: CheckOutcome, reason: ReasonCode
) -> None:
    result = _evaluate(PolicyFacts(policy_period=PERIOD), TreatmentFacts(treatment_date))
    assert result == [(outcome.value, reason.value)]


def test_missing_treatment_date() -> None:
    result = _evaluate(PolicyFacts(policy_period=PERIOD), TreatmentFacts())
    assert result == [(CheckOutcome.MISSING_INFORMATION, ReasonCode.TREATMENT_DATE_MISSING)]


def test_missing_policy_period() -> None:
    result = _evaluate(PolicyFacts(), TreatmentFacts(date(2026, 3, 1)))
    assert result == [(CheckOutcome.MISSING_INFORMATION, ReasonCode.POLICY_PERIOD_MISSING)]


def test_cites_policy_page_and_treatment_document() -> None:
    bill = SourceRef.document_page(DocumentType.DISCHARGE_SUMMARY, 1)
    findings = PolicyStatusCheck().evaluate(
        context(
            policy=PolicyFacts(policy_period=PERIOD),
            treatment=TreatmentFacts(date(2026, 3, 1), treatment_date_source=bill),
        ),
        RULES,
    )
    assert findings[0].sources == (policy_page(2), bill)


def test_renewal_breaks_and_porting_are_recorded() -> None:
    gap = Sourced(DateRange(date(2024, 1, 1), date(2024, 1, 20)), policy_page(3))
    policy = PolicyFacts(
        policy_period=PERIOD,
        coverage_breaks=(gap,),
        ported_from_previous_insurer=Sourced(True, policy_page(4)),
    )
    findings = PolicyStatusCheck().evaluate(
        context(policy=policy, treatment=TreatmentFacts(date(2026, 3, 1))), RULES
    )
    continuity = [f for f in findings if f.finding_type is FindingType.COVERAGE_CONTINUITY]
    assert [(f.outcome, f.reason) for f in continuity] == [
        (CheckOutcome.OPEN_CONDITION, ReasonCode.COVERAGE_BREAK_RECORDED),
        (CheckOutcome.SATISFIED, ReasonCode.PORTED_COVERAGE_RECORDED),
    ]
    assert continuity[0].details["break_start"] == date(2024, 1, 1)


def test_not_ported_is_not_reported() -> None:
    policy = PolicyFacts(
        policy_period=PERIOD, ported_from_previous_insurer=Sourced(False, PERIOD.source)
    )
    findings = PolicyStatusCheck().evaluate(
        context(policy=policy, treatment=TreatmentFacts(date(2026, 3, 1))), RULES
    )
    assert len(findings) == 1
