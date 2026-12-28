"""Rule and RuleSet invariants: what makes a rule configuration acceptable."""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import ConfigurationError
from app.domain.entities import RuleApplicability, RuleSet, RuleSource, RuleVerification
from app.domain.enums import CaseStage, RuleId, RuleStatus, RuleUnit
from app.domain.value_objects import Duration
from tests.unit.domain.builders import TEST_URL, make_rule, make_rule_set

PED = RuleId.WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX
CUTOFF = date(2024, 5, 29)


class TestVerificationEvidence:
    def test_unverified_rule_with_todo_is_accepted(self) -> None:
        assert not make_rule(PED).verified

    def test_verified_rule_with_evidence_is_accepted(self) -> None:
        assert make_rule(PED, verified=True).verified

    def test_verified_without_verification_record_is_rejected(self) -> None:
        rule = make_rule(PED, verified=True)
        with pytest.raises(ConfigurationError, match="verified_on"):
            dataclasses.replace(rule, verification=None)

    def test_verified_without_source_url_is_rejected(self) -> None:
        rule = make_rule(PED, verified=True)
        with pytest.raises(ConfigurationError, match="source URL"):
            dataclasses.replace(rule, source=RuleSource("Circular", "Clause 1", None))

    @pytest.mark.parametrize("field", ["notes", "clause", "conditions"])
    def test_verified_with_open_todo_is_rejected(self, field: str) -> None:
        rule = make_rule(PED, verified=True)
        todo = "TODO(verify): still open"
        changed: dict[str, object]
        if field == "notes":
            changed = {"notes": todo}
        elif field == "clause":
            changed = {"source": RuleSource("Circular", todo, TEST_URL)}
        else:
            changed = {"applicability": RuleApplicability(frozenset(CaseStage), todo)}
        with pytest.raises(ConfigurationError, match="TODO"):
            dataclasses.replace(rule, **changed)  # type: ignore[arg-type]

    def test_unverified_without_todo_note_is_rejected(self) -> None:
        rule = make_rule(PED)
        with pytest.raises(ConfigurationError, match="TODO"):
            dataclasses.replace(rule, notes="Looks right.")


class TestValueMatchesUnit:
    @pytest.mark.parametrize(
        ("value", "unit"),
        [
            (True, RuleUnit.MONTHS),
            (-1, RuleUnit.MONTHS),
            (Decimal(3), RuleUnit.DAYS),
            (Decimal("100.5"), RuleUnit.PERCENT),
            (5, RuleUnit.PERCENT),
            (Decimal(-1), RuleUnit.AMOUNT_INR),
            ((), RuleUnit.CATEGORY_LIST),
            (("ok", " "), RuleUnit.CATEGORY_LIST),
            (36, RuleUnit.CATEGORY_LIST),
        ],
    )
    def test_mismatches_are_rejected(self, value: object, unit: RuleUnit) -> None:
        with pytest.raises(ConfigurationError):
            make_rule(PED, value=value, unit=unit)  # type: ignore[arg-type]

    def test_duration_accessor(self) -> None:
        assert make_rule(PED).as_duration() == Duration.months(36)

    def test_wrong_accessor_raises(self) -> None:
        with pytest.raises(ConfigurationError):
            make_rule(PED).as_categories()
        with pytest.raises(ConfigurationError):
            make_rule(RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES).as_duration()


class TestApplicabilityAndSource:
    def test_requires_at_least_one_stage(self) -> None:
        with pytest.raises(ConfigurationError, match="stage"):
            make_rule(PED, stages=frozenset())

    def test_requires_conditions_text(self) -> None:
        with pytest.raises(ConfigurationError, match="applicability"):
            dataclasses.replace(
                make_rule(PED), applicability=RuleApplicability(frozenset(CaseStage), " ")
            )

    def test_requires_source_clause(self) -> None:
        with pytest.raises(ConfigurationError, match="source"):
            dataclasses.replace(make_rule(PED), source=RuleSource("Circular", " "))


class TestStatusFor:
    def test_unverified_rule_applies_but_not_verified(self) -> None:
        status = make_rule(PED).status_for(CaseStage.PRE_CLAIM, date(2025, 1, 1))
        assert status is RuleStatus.APPLIES_NOT_VERIFIED

    def test_verified_rule(self) -> None:
        status = make_rule(PED, verified=True).status_for(CaseStage.PRE_CLAIM, None)
        assert status is RuleStatus.APPLIES_VERIFIED

    def test_other_stage_does_not_apply(self) -> None:
        rule = make_rule(PED, stages=frozenset({CaseStage.POST_CLAIM}))
        assert rule.status_for(CaseStage.PRE_CLAIM, None) is RuleStatus.DOES_NOT_APPLY

    def test_policy_before_cutoff_does_not_apply(self) -> None:
        rule = make_rule(PED, cutoff=CUTOFF)
        assert rule.status_for(CaseStage.PRE_CLAIM, date(2024, 5, 28)) is RuleStatus.DOES_NOT_APPLY
        assert rule.status_for(CaseStage.PRE_CLAIM, CUTOFF) is RuleStatus.APPLIES_NOT_VERIFIED

    def test_unknown_policy_start_with_cutoff(self) -> None:
        rule = make_rule(PED, cutoff=CUTOFF)
        assert rule.status_for(CaseStage.PRE_CLAIM, None) is RuleStatus.APPLICABILITY_UNKNOWN


class TestRuleSet:
    def test_missing_rule_fails_fast(self) -> None:
        rules = {rule_id: make_rule(rule_id) for rule_id in RuleId if rule_id is not PED}
        with pytest.raises(ConfigurationError, match=PED.value):
            RuleSet(rules=rules, version="test")

    def test_key_must_match_rule_id(self) -> None:
        rules = {rule_id: make_rule(rule_id) for rule_id in RuleId}
        rules[PED] = make_rule(RuleId.MORATORIUM_PERIOD)
        with pytest.raises(ConfigurationError, match="keys"):
            RuleSet(rules=rules, version="test")

    def test_unverified_listing(self) -> None:
        rule_set = make_rule_set(make_rule(PED, verified=True))
        assert PED not in {rule.id for rule in rule_set.unverified()}
        assert len(rule_set.unverified()) == len(RuleId) - 1

    def test_verification_record_is_kept(self) -> None:
        rule = make_rule(PED, verified=True)
        assert rule.verification == RuleVerification(date(2026, 1, 1), "test")
