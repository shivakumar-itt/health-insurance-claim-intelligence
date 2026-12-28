"""Which plans fit what a visitor told us ("code decides, AI explains"). Pure functions.

Plans that cannot fit are removed: ages, cover amount, family type. The rest are ordered by points
for the budget, the waiting period for existing illnesses and the visitor's preferences. Rules and
points come from ``config/plans/suggestions.yaml``. A detail the insurer's documents do not state
never removes a plan; it is reported as not checked.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.domain.evidence import numbers_in
from app.domain.plan_config import Preference, SuggestionSettings
from app.domain.plan_mentions import contains_phrase
from app.domain.plan_needs import Person, PlanNeeds
from app.domain.plan_values import age_range, longest_wait_months
from app.domain.plans import PlanSourceRef, PriceTable


class SuggestionRule(StrEnum):
    AGES = "AGES"
    COVER = "COVER"
    FAMILY = "FAMILY"
    BUDGET = "BUDGET"
    ILLNESS_WAIT = "ILLNESS_WAIT"
    PREFERENCE = "PREFERENCE"


class CheckResult(StrEnum):
    FITS = "FITS"
    WATCH = "WATCH"  # still possible, but the visitor should know
    NOT_CHECKED = "NOT_CHECKED"  # not stated in the documents, or not told by the visitor
    RULED_OUT = "RULED_OUT"


@dataclass(frozen=True, slots=True)
class SuggestionCheck:
    rule: SuggestionRule
    result: CheckResult
    label: str | None = None  # of a preference
    words: str | None = None  # the insurer's own words
    source: PlanSourceRef | None = None


@dataclass(frozen=True, slots=True)
class PlanPrice:
    """Rupees a year for everyone the visitor named, in one area."""

    area: str
    amount: int
    gst_included: bool | None
    source: PlanSourceRef


@dataclass(frozen=True, slots=True)
class SuggestedPlan:
    plan_id: str
    plan: str
    insurer: str
    cover: int | None
    prices: tuple[PlanPrice, ...]
    checks: tuple[SuggestionCheck, ...]


@dataclass(frozen=True, slots=True)
class PlanAdvice:
    """One step of the conversation: the next question, or the plans that fit."""

    needs: PlanNeeds
    asked: tuple[str, ...] = ()  # codes of questions already dealt with
    question_code: str | None = None
    question: str | None = None
    plans: tuple[SuggestedPlan, ...] = ()
    fitting: int = 0  # how many plans fit, shown or not
    ruled_out_by: SuggestionRule | None = None  # if none fits: what removed the most plans


@dataclass(frozen=True, slots=True)
class PlanStatement:
    text: str
    source: PlanSourceRef


@dataclass(frozen=True, slots=True)
class PricedTable:
    table: PriceTable
    source: PlanSourceRef


@dataclass(frozen=True, slots=True)
class PlanCandidate:
    plan_id: str
    plan: str
    insurer: str
    covers: tuple[int, ...]  # ascending; empty: not stated
    families: tuple[str, ...]  # empty: not stated
    statements: Mapping[str, PlanStatement]  # by detail code
    tables: tuple[PricedTable, ...]
    document_hashes: frozenset[str]
    covers_complete: bool = True  # False: the document's words may allow more than ``covers``


@dataclass(frozen=True, slots=True)
class PlanChoice:
    plans: tuple[SuggestedPlan, ...]
    fitting: int
    ruled_out_by: SuggestionRule | None


def choose_plans(
    needs: PlanNeeds,
    candidates: Iterable[PlanCandidate],
    settings: SuggestionSettings,
    usual_cover: int,
) -> PlanChoice:
    """``candidates`` in the site's neutral order, which decides between equal points."""
    fitting: list[tuple[int, SuggestedPlan]] = []
    removed: Counter[SuggestionRule] = Counter()
    for candidate in candidates:
        checks = _basic_checks(needs, candidate, settings)
        failed = [check.rule for check in checks if check.result is CheckResult.RULED_OUT]
        if failed:
            removed.update(failed)
            continue
        cover, prices = _priced(needs, candidate, settings, usual_cover)
        points, scored = _score(needs, candidate, prices, settings)
        plan = SuggestedPlan(
            candidate.plan_id,
            candidate.plan,
            candidate.insurer,
            cover,
            prices,
            (*checks, *scored),
        )
        fitting.append((points, plan))
    fitting.sort(key=lambda scored_plan: -scored_plan[0])  # stable: equal points keep their order
    ruled_out_by = removed.most_common(1)[0][0] if removed and not fitting else None
    return PlanChoice(
        tuple(plan for _, plan in fitting[: settings.most_suggested]), len(fitting), ruled_out_by
    )


def _score(
    needs: PlanNeeds,
    plan: PlanCandidate,
    prices: tuple[PlanPrice, ...],
    settings: SuggestionSettings,
) -> tuple[int, tuple[SuggestionCheck, ...]]:
    scored = [
        *_budget(needs, prices, settings),
        *_illness_wait(needs, plan, settings),
        *(_preference(p, plan) for p in settings.preferences if p.code in needs.preferences),
    ]
    return sum(points for points, _ in scored), tuple(check for _, check in scored)


# ---------------------------------------------------------------- what removes a plan


def _basic_checks(
    needs: PlanNeeds, plan: PlanCandidate, settings: SuggestionSettings
) -> list[SuggestionCheck]:
    checks: list[SuggestionCheck] = []
    for kind, code in settings.joining_age.items():
        people = [person for person in needs.people if person.kind is kind]
        if people:
            checks.append(_ages(people, plan.statements.get(code)))
    if needs.cover is not None:
        if not plan.covers:
            result = CheckResult.NOT_CHECKED
        else:
            missing = CheckResult.RULED_OUT if plan.covers_complete else CheckResult.NOT_CHECKED
            result = CheckResult.FITS if plan.covers[-1] >= needs.cover else missing
        checks.append(SuggestionCheck(SuggestionRule.COVER, result))
    if needs.people:
        wanted = settings.family_type if len(needs.people) > 1 else settings.single_type
        if not plan.families:
            result = CheckResult.NOT_CHECKED
        else:
            result = CheckResult.FITS if wanted in plan.families else CheckResult.RULED_OUT
        stated = plan.statements.get(settings.family_detail)
        checks.append(_check(SuggestionRule.FAMILY, result, stated))
    return checks


def _ages(people: Sequence[Person], stated: PlanStatement | None) -> SuggestionCheck:
    allowed = None if stated is None else age_range(stated.text)
    if allowed is None:
        result = CheckResult.NOT_CHECKED
    elif any(p.age is not None and not allowed.includes(p.age) for p in people):
        result = CheckResult.RULED_OUT
    elif any(person.age is None for person in people):
        result = CheckResult.NOT_CHECKED
    else:
        result = CheckResult.FITS
    return _check(SuggestionRule.AGES, result, stated)


# ---------------------------------------------------------------- what orders the plans

_Scored = tuple[int, SuggestionCheck]


def _budget(
    needs: PlanNeeds, prices: Sequence[PlanPrice], settings: SuggestionSettings
) -> list[_Scored]:
    if needs.budget is None:
        return []
    points = settings.budget_points
    rule = SuggestionRule.BUDGET
    if not prices:
        return [(points.not_checked, SuggestionCheck(rule, CheckResult.NOT_CHECKED))]
    within = [price.area for price in prices if price.amount <= needs.budget]
    if len(within) == len(prices):
        return [(points.within, SuggestionCheck(rule, CheckResult.FITS))]
    if within:
        # The label names the areas where the price is within the budget.
        check = SuggestionCheck(rule, CheckResult.WATCH, label="; ".join(within))
        return [(points.within_in_some_areas, check)]
    return [(points.over, SuggestionCheck(rule, CheckResult.WATCH))]


def _illness_wait(
    needs: PlanNeeds, plan: PlanCandidate, settings: SuggestionSettings
) -> list[_Scored]:
    if not needs.illness:
        return []
    waits = settings.illness_wait
    stated = plan.statements.get(waits.detail)
    months = None if stated is None else longest_wait_months(stated.text)
    if months is None:
        check = _check(SuggestionRule.ILLNESS_WAIT, CheckResult.NOT_CHECKED, stated)
        return [(waits.not_checked, check)]
    points = next((step.points for step in waits.steps if months <= step.up_to_months), 0)
    # Even a short wait matters to someone who is ill now, so it is always something to watch.
    return [(points, _check(SuggestionRule.ILLNESS_WAIT, CheckResult.WATCH, stated))]


def _preference(wanted: Preference, plan: PlanCandidate) -> _Scored:
    stated = plan.statements.get(wanted.detail)
    if stated is None:
        points, result = wanted.not_checked, CheckResult.NOT_CHECKED
    elif contains_phrase(stated.text, wanted.against_words) or (
        wanted.against_if_number and numbers_in(stated.text) - {"0"}
    ):
        points, result = 0, CheckResult.WATCH
    elif contains_phrase(stated.text, wanted.for_words):
        points, result = wanted.points, CheckResult.FITS
    else:
        points, result = wanted.not_checked, CheckResult.NOT_CHECKED
    return points, _check(SuggestionRule.PREFERENCE, result, stated, wanted.label)


def _check(
    rule: SuggestionRule,
    result: CheckResult,
    stated: PlanStatement | None,
    label: str | None = None,
) -> SuggestionCheck:
    if stated is None:
        return SuggestionCheck(rule, result, label)
    return SuggestionCheck(rule, result, label, stated.text, stated.source)


# ---------------------------------------------------------------- prices


def _priced(
    needs: PlanNeeds, plan: PlanCandidate, settings: SuggestionSettings, usual_cover: int
) -> tuple[int | None, tuple[PlanPrice, ...]]:
    """The smallest cover that is enough, preferring one with a price for everybody."""
    if needs.cover is not None:
        enough = [cover for cover in plan.covers if cover >= needs.cover]
    else:  # not told: the cover used for the example prices on the plan cards
        enough = sorted(plan.covers, key=lambda cover: abs(cover - usual_cover))[:1]
    ages = [person.age for person in needs.people if person.age is not None]
    if ages and len(ages) == len(needs.people):
        for cover in enough:
            prices = _prices(ages, cover, plan, settings)
            if prices:
                return cover, prices
    return (enough[0] if enough else None), ()


def _prices(
    ages: Sequence[int], cover: int, plan: PlanCandidate, settings: SuggestionSettings
) -> tuple[PlanPrice, ...]:
    found: list[PlanPrice] = []
    for priced in plan.tables:
        amounts = [priced.table.amount(age, cover) for age in ages]
        known = [amount for amount in amounts if amount is not None]
        if len(known) != len(ages):
            continue
        total = known[0] if len(ages) == 1 else _family_price(known, plan, settings)
        if total is not None:
            found.append(
                PlanPrice(priced.table.label, total, priced.table.gst_included, priced.source)
            )
    return tuple(found)


def _family_price(
    amounts: Sequence[int], plan: PlanCandidate, settings: SuggestionSettings
) -> int | None:
    """Only by the rule printed in the plan's current document; None without one."""
    rule = settings.family_prices.get(plan.plan_id)
    if rule is None or rule.document_hash not in plan.document_hashes:
        return None
    members = max((n for n in rule.discount_by_members if n <= len(amounts)), default=None)
    if members is None:
        return None
    return round(sum(amounts) * (100 - rule.discount_by_members[members]) / 100)
