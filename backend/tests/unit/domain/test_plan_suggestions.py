"""Which plans are suggested, in what order, and at what price. Plans and people are made up."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest

from app.domain.plan_config import FamilyPriceRule
from app.domain.plan_needs import Person, PersonKind, PlanNeeds
from app.domain.plan_suggestions import (
    CheckResult,
    PlanCandidate,
    PlanChoice,
    PlanStatement,
    PricedTable,
    SuggestionRule,
    choose_plans,
)
from app.domain.plans import PlanSourceRef, PriceRow, PriceTable
from tests.unit.services.plan_fakes import suggestion_settings

LAKH = 100_000
USUAL_COVER = 10 * LAKH
FILE = "f" * 64
SETTINGS = suggestion_settings()
SOURCE = PlanSourceRef("a", "Plan", "Insurer", "Sheet", "https://insurer.example/a.pdf", 1)
ADULT, CHILD = PersonKind.ADULT, PersonKind.CHILD
FAMILY = (Person(ADULT, 34), Person(ADULT, 32), Person(CHILD, 4))
STATED = {"ADULT_AGE": "18 to 65 years", "CHILD_AGE": "91 days to 25 years"}


def _table(area: str, *rows: tuple[int, int | None, int], cover: int = USUAL_COVER) -> PricedTable:
    prices = tuple(PriceRow(low, high, (amount,)) for low, high, amount in rows)
    return PricedTable(PriceTable(area, "One person", False, "sheet", 1, (cover,), prices), SOURCE)


def _plan(name: str = "a", **changes: object) -> PlanCandidate:
    stated = changes.pop("stated", {})
    assert isinstance(stated, Mapping)
    plan = PlanCandidate(
        plan_id=name,
        plan=name.upper(),
        insurer="Insurer",
        covers=(5 * LAKH, USUAL_COVER),
        families=("INDIVIDUAL", "FAMILY"),
        statements={k: PlanStatement(v, SOURCE) for k, v in {**STATED, **stated}.items()},
        tables=(),
        document_hashes=frozenset({FILE}),
    )
    return replace(plan, **changes)  # type: ignore[arg-type]


def _choose(needs: PlanNeeds, *plans: PlanCandidate) -> PlanChoice:
    return choose_plans(needs, plans, SETTINGS, USUAL_COVER)


def _result(choice: PlanChoice, rule: SuggestionRule) -> list[CheckResult]:
    return [check.result for check in choice.plans[0].checks if check.rule is rule]


# ---------------------------------------------------------------- what removes a plan


@pytest.mark.parametrize(
    ("needs", "plan", "rule"),
    [
        (PlanNeeds(people=(Person(ADULT, 66),)), _plan(), SuggestionRule.AGES),
        (PlanNeeds(people=(Person(CHILD, 26),)), _plan(), SuggestionRule.AGES),
        (PlanNeeds(cover=25 * LAKH), _plan(), SuggestionRule.COVER),
        (PlanNeeds(people=FAMILY), _plan(families=("INDIVIDUAL",)), SuggestionRule.FAMILY),
        (PlanNeeds(people=FAMILY[:1]), _plan(families=("FAMILY",)), SuggestionRule.FAMILY),
    ],
)
def test_a_plan_that_cannot_fit_is_left_out(
    needs: PlanNeeds, plan: PlanCandidate, rule: SuggestionRule
) -> None:
    assert _choose(needs, plan) == PlanChoice((), 0, rule)


def test_the_need_that_removed_most_plans_is_named() -> None:
    needs = PlanNeeds(people=(Person(ADULT, 70),), cover=25 * LAKH)
    small, bigger = _plan("a"), _plan("b", covers=(50 * LAKH,))
    assert _choose(needs, small, bigger, bigger).ruled_out_by is SuggestionRule.AGES


@pytest.mark.parametrize("age", [18, 65])
def test_the_limits_themselves_are_allowed(age: int) -> None:
    assert _choose(PlanNeeds(people=(Person(ADULT, age),)), _plan()).fitting == 1


def test_details_not_stated_or_not_told_never_remove_a_plan() -> None:
    plan = _plan(covers=(), families=(), statements={})
    choice = _choose(PlanNeeds(people=FAMILY, cover=LAKH), plan)
    assert {check.result for check in choice.plans[0].checks} == {CheckResult.NOT_CHECKED}
    unknown_age = _choose(PlanNeeds(people=(Person(ADULT),)), _plan())
    assert _result(unknown_age, SuggestionRule.AGES) == [CheckResult.NOT_CHECKED]


def test_cover_amounts_that_cannot_be_read_never_remove_a_plan() -> None:
    plan = _plan(covers_complete=False)  # only the priced amounts, up to 10 lakh, are known
    assert _result(_choose(PlanNeeds(cover=10 * LAKH), plan), SuggestionRule.COVER) == [
        CheckResult.FITS
    ]
    assert _result(_choose(PlanNeeds(cover=25 * LAKH), plan), SuggestionRule.COVER) == [
        CheckResult.NOT_CHECKED
    ]


def test_only_what_was_told_is_checked() -> None:
    assert _choose(PlanNeeds(illness=False), _plan()).plans[0].checks == ()


# ---------------------------------------------------------------- order


def test_budget_orders_plans_and_price_unknown_is_in_between() -> None:
    dear = _plan("dear", tables=(_table("All", (0, None, 30_000)),))
    unknown = _plan("unknown")
    cheap = _plan("cheap", tables=(_table("All", (0, None, 9_000)),))
    needs = PlanNeeds(people=FAMILY[:1], cover=USUAL_COVER, budget=10_000)
    choice = _choose(needs, dear, unknown, cheap)
    assert [plan.plan_id for plan in choice.plans] == ["cheap", "unknown"]
    assert choice.fitting == 3
    budget = [plan.checks[-1].result for plan in _choose(needs, cheap, dear).plans]
    assert budget == [CheckResult.FITS, CheckResult.WATCH]


def test_a_price_within_budget_only_in_some_areas_says_where() -> None:
    plan = _plan(tables=(_table("Villages", (0, None, 9_000)), _table("Cities", (0, None, 11_000))))
    choice = _choose(PlanNeeds(people=FAMILY[:1], cover=USUAL_COVER, budget=10_000), plan)
    check = choice.plans[0].checks[-1]
    assert (check.result, check.label) == (CheckResult.WATCH, "Villages")


def test_a_shorter_wait_comes_first_only_if_someone_is_ill() -> None:
    long = _plan("long", stated={"EXISTING_WAIT": "48 months"})
    short = _plan("short", stated={"EXISTING_WAIT": "2 years"})
    assert [p.plan_id for p in _choose(PlanNeeds(illness=True), long, short).plans] == [
        "short",
        "long",
    ]
    assert _choose(PlanNeeds(illness=False), long, short).plans[0].plan_id == "long"


@pytest.mark.parametrize(
    ("code", "words", "result"),
    [
        ("MATERNITY", "Covered after 24 months", CheckResult.FITS),
        ("MATERNITY", "Maternity is not covered", CheckResult.WATCH),
        ("MATERNITY", "See the policy", CheckResult.NOT_CHECKED),
        ("CO_PAYMENT", "No co-payment", CheckResult.FITS),
        ("CO_PAYMENT", "No co-payment up to age 60, then 20%", CheckResult.WATCH),
    ],
)
def test_preferences_are_read_from_the_insurers_words(
    code: str, words: str, result: CheckResult
) -> None:
    wanted = next(p.code for p in SETTINGS.preferences if p.detail == code)
    choice = _choose(PlanNeeds(preferences=(wanted,)), _plan(stated={code: words}))
    (check,) = choice.plans[0].checks
    assert (check.result, check.words, check.source) == (result, words, SOURCE)


def test_equal_points_keep_the_neutral_order() -> None:
    choice = _choose(PlanNeeds(cover=LAKH), _plan("a"), _plan("b"), _plan("c"))
    assert [plan.plan_id for plan in choice.plans] == ["a", "b"]


# ---------------------------------------------------------------- prices


def test_the_smallest_cover_that_is_enough_is_priced() -> None:
    covers = (5 * LAKH, USUAL_COVER, 25 * LAKH)
    plan = _plan(covers=covers, tables=(_table("All", (0, None, 9_000)),))
    chosen = _choose(PlanNeeds(people=FAMILY[:1], cover=7 * LAKH), plan).plans[0]
    assert (chosen.cover, chosen.prices[0].amount) == (USUAL_COVER, 9_000)


def _family(rule: FamilyPriceRule, prices: Mapping[int, int]) -> list[int]:
    settings = replace(SETTINGS, family_prices={"a": rule})
    table = _table("All", *((age, age, amount) for age, amount in prices.items()))
    people = tuple(Person(ADULT, age) for age in prices)
    plan = _plan(statements={}, tables=(table,))
    choice = choose_plans(PlanNeeds(people=people), [plan], settings, USUAL_COVER)
    return [price.amount for price in choice.plans[0].prices]


@pytest.mark.parametrize(("members", "total"), [(2, 1_900), (3, 2_700), (4, 3_400), (6, 5_100)])
def test_discount_by_number_of_members(members: int, total: int) -> None:
    rule = FamilyPriceRule(FILE, {2: 5, 3: 10, 4: 15})
    assert _family(rule, {20 + n: 1_000 for n in range(members)}) == [total]


def test_no_family_price_without_a_rule_for_the_current_document() -> None:
    changed = FamilyPriceRule("0" * 64, {2: 5})
    assert _family(changed, {30: 1_000, 31: 1_000}) == []
    assert _family(changed, {30: 1_000}) == [1_000]  # one person needs no rule


def test_no_price_if_one_member_has_none() -> None:
    plan = _plan(tables=(_table("All", (18, None, 9_000)),))
    choice = _choose(PlanNeeds(people=FAMILY, budget=50_000), plan)
    assert choice.plans[0].prices == ()
    assert _result(choice, SuggestionRule.BUDGET) == [CheckResult.NOT_CHECKED]
