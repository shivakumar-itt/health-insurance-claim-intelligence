"""Builders for synthetic domain objects used by the tests.

All numbers here are made-up test values chosen to exercise the logic. They are NOT
regulatory values; the real candidates live (unverified) in config/rules/*.yaml.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import TypeVar

from app.domain.entities import (
    VERIFY_MARKER,
    ClaimContext,
    ExtractedField,
    PolicyFacts,
    Rule,
    RuleApplicability,
    RuleSet,
    RuleSource,
    RuleValue,
    RuleVerification,
    TreatmentFacts,
)
from app.domain.enums import CaseStage, RuleGroup, RuleId, RuleUnit
from app.domain.rules.cross_document import MatchingThresholds
from app.domain.value_objects import DateRange, Sourced, SourceRef

T = TypeVar("T")

TEST_URL = "https://example.invalid/synthetic-circular"
ALL_STAGES = frozenset(CaseStage)

THRESHOLDS = MatchingThresholds(name_likely_same=85.0, text_likely_same=80.0)

_DEFAULTS: dict[RuleId, tuple[RuleGroup, RuleValue, RuleUnit]] = {
    RuleId.WAITING_PERIOD_INITIAL_MAX: (RuleGroup.WAITING_PERIOD, 30, RuleUnit.DAYS),
    RuleId.WAITING_PERIOD_SPECIFIC_ILLNESS_MAX: (RuleGroup.WAITING_PERIOD, 36, RuleUnit.MONTHS),
    RuleId.WAITING_PERIOD_PRE_EXISTING_DISEASE_MAX: (
        RuleGroup.WAITING_PERIOD,
        36,
        RuleUnit.MONTHS,
    ),
    RuleId.MORATORIUM_PERIOD: (RuleGroup.MORATORIUM, 60, RuleUnit.MONTHS),
    RuleId.PROPORTIONATE_DEDUCTION_EXEMPT_CATEGORIES: (
        RuleGroup.EXCLUSIONS_LIMITS,
        ("Pharmacy", "Implants", "Diagnostics"),
        RuleUnit.CATEGORY_LIST,
    ),
}


def make_rule(
    rule_id: RuleId,
    *,
    value: RuleValue | None = None,
    unit: RuleUnit | None = None,
    verified: bool = False,
    cutoff: date | None = None,
    stages: frozenset[CaseStage] = ALL_STAGES,
) -> Rule:
    group, default_value, default_unit = _DEFAULTS[rule_id]
    note = "Synthetic test rule." if verified else f"{VERIFY_MARKER}: synthetic test rule."
    return Rule(
        id=rule_id,
        name=f"Synthetic {rule_id.value}",
        group=group,
        value=default_value if value is None else value,
        unit=default_unit if unit is None else unit,
        source=RuleSource("Synthetic circular", "Clause 1", TEST_URL if verified else None),
        effective_date=date(2024, 1, 1),
        verified=verified,
        applicability=RuleApplicability(
            stages=stages,
            conditions="Synthetic applicability.",
            policy_periods_starting_on_or_after=cutoff,
        ),
        rules_version="test",
        notes=note,
        verification=RuleVerification(date(2026, 1, 1), "test") if verified else None,
    )


def make_rule_set(*overrides: Rule) -> RuleSet:
    rules = {rule_id: make_rule(rule_id) for rule_id in RuleId}
    rules.update({rule.id: rule for rule in overrides})
    return RuleSet(rules=rules, version="test")


def policy_page(page: int, section: str | None = None) -> SourceRef:
    return SourceRef.policy_page(page, section)


def sourced(value: T, page: int = 1) -> Sourced[T]:
    return Sourced(value, policy_page(page))


def active_policy(start: date, end: date, page: int = 1) -> Sourced[DateRange]:
    return Sourced(DateRange(start, end), policy_page(page))


def context(
    *,
    stage: CaseStage = CaseStage.PRE_CLAIM,
    policy: PolicyFacts | None = None,
    treatment: TreatmentFacts | None = None,
    fields: Sequence[ExtractedField] = (),
) -> ClaimContext:
    return ClaimContext(
        stage=stage,
        policy=policy or PolicyFacts(),
        treatment=treatment or TreatmentFacts(),
        extracted_fields=tuple(fields),
    )


def money_value(amount: int | str) -> Decimal:
    return Decimal(amount).quantize(Decimal("0.01"))
