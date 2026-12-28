"""Response bodies for insurance plans."""

from __future__ import annotations

from datetime import datetime

from app.api.schemas.base import ApiModel
from app.domain.plans import PlanFact, PriceTable
from app.services.plan_catalogue import ExamplePrice, Highlight, PlanList, PlanPage, PlanSummary


class HighlightOut(ApiModel):
    label: str
    value: str


class ExamplePriceOut(ApiModel):
    amount: int
    cover: int
    age: int
    label: str
    applies_to: str
    gst_included: bool | None


class PlanSummaryOut(ApiModel):
    id: str
    insurer: str
    name: str
    covers: list[int]
    families: list[str]
    waiting: HighlightOut | None
    highlights: list[HighlightOut]
    price: ExamplePriceOut | None
    checked_at: datetime
    outdated: bool


class FamilyOptionOut(ApiModel):
    code: str
    label: str


class PlanListOut(ApiModel):
    plans: list[PlanSummaryOut]
    cover_options: list[int]
    family_options: list[FamilyOptionOut]


class PlanFactOut(ApiModel):
    value: str
    quote: str
    document: str
    page: int


class PlanDetailOut(ApiModel):
    label: str
    facts: list[PlanFactOut]


class PlanDetailGroupOut(ApiModel):
    title: str
    details: list[PlanDetailOut]


class PlanDocumentOut(ApiModel):
    key: str
    title: str
    url: str


class PriceRowOut(ApiModel):
    age_from: int
    age_to: int | None
    amounts: list[int | None]


class PriceTableOut(ApiModel):
    label: str
    applies_to: str
    gst_included: bool | None
    document: str
    page: int
    covers: list[int]
    rows: list[PriceRowOut]


class PlanPageOut(ApiModel):
    plan: PlanSummaryOut
    uins: list[str]
    documents: list[PlanDocumentOut]
    groups: list[PlanDetailGroupOut]
    price_tables: list[PriceTableOut]


def plan_list_out(found: PlanList) -> PlanListOut:
    return PlanListOut(
        plans=[_summary(plan) for plan in found.plans],
        cover_options=list(found.cover_options),
        family_options=[FamilyOptionOut(code=o.code, label=o.label) for o in found.family_options],
    )


def plan_page_out(page: PlanPage) -> PlanPageOut:
    content = page.version.content
    return PlanPageOut(
        plan=_summary(page.summary),
        uins=list(content.uins),
        documents=[PlanDocumentOut(key=d.key, title=d.title, url=d.url) for d in content.documents],
        groups=[
            PlanDetailGroupOut(
                title=group.title,
                details=[
                    PlanDetailOut(label=detail.label, facts=[_fact(fact) for fact in detail.facts])
                    for detail in group.details
                ],
            )
            for group in page.groups
        ],
        price_tables=[_price_table(table) for table in content.price_tables],
    )


def _summary(plan: PlanSummary) -> PlanSummaryOut:
    return PlanSummaryOut(
        id=plan.id,
        insurer=plan.insurer,
        name=plan.name,
        covers=list(plan.covers),
        families=list(plan.families),
        waiting=None if plan.waiting is None else _highlight(plan.waiting),
        highlights=[_highlight(item) for item in plan.highlights],
        price=None if plan.price is None else _example_price(plan.price),
        checked_at=plan.checked_at,
        outdated=plan.outdated,
    )


def _highlight(item: Highlight) -> HighlightOut:
    return HighlightOut(label=item.label, value=item.value)


def _example_price(price: ExamplePrice) -> ExamplePriceOut:
    return ExamplePriceOut(
        amount=price.amount,
        cover=price.cover,
        age=price.age,
        label=price.label,
        applies_to=price.applies_to,
        gst_included=price.gst_included,
    )


def _fact(fact: PlanFact) -> PlanFactOut:
    return PlanFactOut(value=fact.value, quote=fact.quote, document=fact.document, page=fact.page)


def _price_table(table: PriceTable) -> PriceTableOut:
    return PriceTableOut(
        label=table.label,
        applies_to=table.applies_to,
        gst_included=table.gst_included,
        document=table.document,
        page=table.page,
        covers=list(table.covers),
        rows=[
            PriceRowOut(age_from=r.age_from, age_to=r.age_to, amounts=list(r.amounts))
            for r in table.rows
        ],
    )
