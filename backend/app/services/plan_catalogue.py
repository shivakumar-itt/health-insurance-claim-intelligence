"""The plans visitors see: approved versions of the plans in the settings, with what each card and
page shows worked out from the insurer's own words and price tables."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.core.errors import NotFoundError
from app.domain.plan_config import FamilyOption, PlanSettings, PlanSource
from app.domain.plan_values import cover_amounts
from app.domain.plans import PlanFact, PlanVersion, PlanVersionStatus, PriceTable
from app.domain.ports import PlanRepository
from app.services.case_workflow import Clock


@dataclass(frozen=True, slots=True)
class Highlight:
    label: str
    value: str


@dataclass(frozen=True, slots=True)
class ExamplePrice:
    amount: int
    cover: int
    age: int
    label: str
    applies_to: str
    gst_included: bool | None


@dataclass(frozen=True, slots=True)
class PlanSummary:
    id: str
    insurer: str
    name: str
    covers: tuple[int, ...]  # empty: not stated plainly in the document
    families: tuple[str, ...]
    waiting: Highlight | None
    highlights: tuple[Highlight, ...]
    price: ExamplePrice | None
    checked_at: datetime
    outdated: bool


@dataclass(frozen=True, slots=True)
class DetailView:
    code: str
    label: str
    facts: tuple[PlanFact, ...]  # empty: not found in the document


@dataclass(frozen=True, slots=True)
class DetailGroupView:
    title: str
    details: tuple[DetailView, ...]


@dataclass(frozen=True, slots=True)
class PlanPage:
    summary: PlanSummary
    version: PlanVersion
    groups: tuple[DetailGroupView, ...]


@dataclass(frozen=True, slots=True)
class PlanList:
    plans: tuple[PlanSummary, ...]
    cover_options: tuple[int, ...]
    family_options: tuple[FamilyOption, ...]


class PlanCatalogueService:
    def __init__(self, settings: PlanSettings, plans: PlanRepository, clock: Clock) -> None:
        self._settings = settings
        self._plans = plans
        self._clock = clock

    def list_plans(self) -> PlanList:
        """Approved plans by insurer and name, so that no plan is promoted."""
        filters = self._settings.filters
        summaries = tuple(page.summary for page in self.list_pages())
        return PlanList(summaries, filters.cover_at_least, filters.families)

    def list_pages(self) -> list[PlanPage]:
        """Everything about every approved plan, in the same order."""
        pages = [
            self._page(source, version)
            for version in self._plans.list_approved()
            if (source := self._settings.plans.get(version.plan_id)) is not None
        ]
        return sorted(pages, key=lambda p: (p.summary.insurer.lower(), p.summary.name.lower()))

    def get_plan(self, plan_id: str) -> PlanPage:
        source = self._settings.plans.get(plan_id)
        version = self._plans.get(plan_id, PlanVersionStatus.APPROVED) if source else None
        if source is None or version is None:
            msg = "Plan not found"
            raise NotFoundError(msg)
        return self._page(source, version)

    def _page(self, source: PlanSource, version: PlanVersion) -> PlanPage:
        groups = tuple(
            DetailGroupView(
                group.title,
                tuple(DetailView(d.code, d.label, _facts(version, d.code)) for d in group.details),
            )
            for group in self._settings.groups
        )
        return PlanPage(self._summary(source, version), version, groups)

    def _summary(self, source: PlanSource, version: PlanVersion) -> PlanSummary:
        card = self._settings.card
        highlights = (self._highlight(version, code) for code in card.highlights)
        age_limit = timedelta(days=self._settings.stale_after_days)
        return PlanSummary(
            id=source.id,
            insurer=source.insurer,
            name=source.name,
            covers=self._covers(version),
            families=self._families(version),
            waiting=self._highlight(version, card.waiting),
            highlights=tuple(item for item in highlights if item is not None),
            price=_example_price(
                version.content.price_tables, card.example_age, card.example_cover
            ),
            checked_at=version.checked_at,
            outdated=self._clock() - version.checked_at > age_limit,
        )

    def _highlight(self, version: PlanVersion, code: str) -> Highlight | None:
        facts = _facts(version, code)
        return Highlight(self._label(code), facts[0].value) if facts else None

    def _label(self, code: str) -> str:
        return next(d.label for g in self._settings.groups for d in g.details if d.code == code)

    def _covers(self, version: PlanVersion) -> tuple[int, ...]:
        """Those stated and those priced: a price table may leave out some of the amounts."""
        stated = _facts(version, self._settings.filters.cover_detail)
        found = {cover for fact in stated for cover in cover_amounts(fact.value)}
        found.update(cover for table in version.content.price_tables for cover in table.covers)
        return tuple(sorted(found))

    def _families(self, version: PlanVersion) -> tuple[str, ...]:
        filters = self._settings.filters
        text = " ".join(fact.value for fact in _facts(version, filters.family_detail)).lower()
        return tuple(
            option.code for option in filters.families if any(word in text for word in option.words)
        )


def _facts(version: PlanVersion, code: str) -> tuple[PlanFact, ...]:
    return tuple(fact for fact in version.content.facts if fact.code == code)


def _example_price(
    tables: tuple[PriceTable, ...], age: int, wanted_cover: int
) -> ExamplePrice | None:
    """From the first table: the wanted cover, else the nearest one offered at that age."""
    if not tables:
        return None
    table = tables[0]
    offered = [cover for cover in table.covers if table.amount(age, cover) is not None]
    if not offered:
        return None
    cover = min(offered, key=lambda option: abs(option - wanted_cover))
    amount = table.amount(age, cover)
    if amount is None:
        return None
    return ExamplePrice(amount, cover, age, table.label, table.applies_to, table.gst_included)
