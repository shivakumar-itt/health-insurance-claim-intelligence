"""Loads the plan settings in ``config/plans/`` (validated, fail fast)."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Final, Self, TypeVar
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.errors import ConfigurationError
from app.core.logging import CONTEXT_KEY
from app.domain.plan_config import (
    BudgetPoints,
    FamilyOption,
    FamilyPriceRule,
    IllnessWaitPoints,
    NeedsQuestion,
    PlanCardSettings,
    PlanChatSettings,
    PlanDetail,
    PlanDetailGroup,
    PlanDocumentSource,
    PlanFilterSettings,
    PlanSettings,
    PlanSource,
    Preference,
    PriceTableSource,
    SearchTopic,
    SuggestionSettings,
    UrgentHelp,
    WaitStep,
)
from app.domain.plan_mentions import OtherPlansWords
from app.domain.plan_needs import Need, PersonKind

logger = logging.getLogger(__name__)

SOURCES_FILE: Final = "sources.yaml"
CATALOGUE_FILE: Final = "catalogue.yaml"
CHAT_FILE: Final = "chat.yaml"
SUGGESTIONS_FILE: Final = "suggestions.yaml"
SECURE_SCHEME: Final = "https"
VERSION_SEPARATOR: Final = "/"

Slug = Annotated[str, Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)]
Code = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=64)]
Text = Annotated[str, Field(min_length=1)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Document(_Strict):
    key: Slug
    title: Text
    url: Text
    read_details: bool


class _PriceTable(_Strict):
    document: Slug
    label: Text
    applies_to: Text
    gst_included: bool | None  # empty: the document does not say
    start_after: Text
    table_on_page: int | None = Field(default=None, ge=1)
    columns: tuple[int, int] | None = None
    text_down_columns: bool = False

    @model_validator(mode="after")
    def _layout(self) -> Self:
        if self.columns is not None and not 1 <= self.columns[0] < self.columns[1]:
            msg = f"columns of '{self.label}' must be the first and the last, counted from 1"
            raise ValueError(msg)
        if self.text_down_columns and (self.columns or self.table_on_page):
            msg = f"text_down_columns of '{self.label}' cannot go with columns or table_on_page"
            raise ValueError(msg)
        return self


class _Plan(_Strict):
    id: Slug
    insurer: Text
    name: Text
    documents: list[_Document] = Field(min_length=1)
    price_tables: list[_PriceTable] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        keys = [document.key for document in self.documents]
        _unique(keys, f"document keys of {self.id}")
        _known((table.document for table in self.price_tables), keys, f"price_tables of {self.id}")
        if not any(document.read_details for document in self.documents):
            msg = f"{self.id} has no document with read_details: true"
            raise ValueError(msg)
        return self


class _Sources(_Strict):
    version: Text
    allowed_hosts: list[Text] = Field(min_length=1)
    plans: list[_Plan]

    @model_validator(mode="after")
    def _links_allowed(self) -> Self:
        _unique([plan.id for plan in self.plans], "plan ids")
        for plan in self.plans:
            for document in plan.documents:
                link = urlsplit(document.url)
                if link.scheme != SECURE_SCHEME or link.hostname not in self.allowed_hosts:
                    msg = f"{plan.id}: {document.key} must be an https link to an allowed host"
                    raise ValueError(msg)
        return self


class _Detail(_Strict):
    code: Code
    label: Text
    describe: Text
    most: int = Field(default=1, ge=1)
    refuse_if_quoted: tuple[Text, ...] = ()
    page_words: tuple[Annotated[str, Field(min_length=1, pattern=r"^[^A-Z]+$")], ...] = ()
    say_first_if_quoted: dict[Text, Text] = Field(default_factory=dict)
    say_first_unless_quoted: tuple[Text, ...] = ()


class _Group(_Strict):
    code: Code
    title: Text
    search_words: list[Text] = Field(min_length=1)
    details: list[_Detail] = Field(min_length=1)


class _Card(_Strict):
    example_age: int = Field(ge=0)
    example_cover: int = Field(gt=0)
    waiting: Code
    highlights: list[Code]


class _Family(_Strict):
    code: Code
    label: Text
    words: list[Text] = Field(min_length=1)


class _Filters(_Strict):
    cover_at_least: list[Annotated[int, Field(gt=0)]]
    cover_detail: Code
    family_detail: Code
    families: list[_Family]


class _Catalogue(_Strict):
    version: Text
    stale_after_days: int = Field(gt=0)
    blank_value_patterns: list[re.Pattern[str]]
    words_with_lost_letters: list[Text]
    card: _Card
    filters: _Filters
    groups: list[_Group] = Field(min_length=1)

    @model_validator(mode="after")
    def _codes_defined(self) -> Self:
        codes = [detail.code for group in self.groups for detail in group.details]
        _unique(codes, "detail codes")
        used = (
            self.card.waiting,
            *self.card.highlights,
            self.filters.cover_detail,
            self.filters.family_detail,
        )
        _known(used, codes, "card and filters")
        return self


Names = Annotated[list[Text], Field(min_length=1)]


class _SearchTopic(_Strict):
    search: Text
    words: Names


class _OtherPlans(_Strict):
    other: Names
    between: list[Text]
    plans: Names
    alone: Names


class _UrgentHelp(_Strict):
    need: Text
    number: str = Field(pattern=r"^\d{3,}$")
    source: Text  # the official page the number was checked on


class _Chat(_Strict):
    version: Text
    plans_per_question: int = Field(ge=1)
    passages_per_question: int = Field(ge=1)
    name_match_threshold: float = Field(gt=0, le=100)
    exact_below_letters: int = Field(ge=0)
    everyday_words: list[Text]
    plan_names: dict[Slug, Names]
    insurer_names: dict[Text, Names]
    claim_page_words: list[Text]
    other_plans: _OtherPlans
    detail_words: dict[Code, Names]
    price_words: Names
    compare_words: Names
    search_topics: list[_SearchTopic]
    urgent_help: list[_UrgentHelp] = Field(min_length=1)
    urgent_leave_out: Names
    never_say: list[Text]
    never_say_except: list[Text]
    ask_words: list[Text]
    never_promise: list[Text]


Points = Annotated[int, Field(ge=0)]
Percent = Annotated[int, Field(gt=0, lt=100)]


class _Question(_Strict):
    code: Code
    text: Text
    asks: list[Need] = Field(min_length=1)


class _BudgetPoints(_Strict):
    within: Points
    within_in_some_areas: Points
    not_checked: Points
    over: Points


class _WaitStep(_Strict):
    up_to_months: int = Field(ge=0)
    points: Points


class _IllnessWait(_Strict):
    detail: Code
    steps: list[_WaitStep] = Field(min_length=1)
    not_checked: Points

    @model_validator(mode="after")
    def _shortest_first(self) -> Self:
        months = [step.up_to_months for step in self.steps]
        if months != sorted(set(months)):
            msg = "illness_wait steps must go from the shortest wait to the longest"
            raise ValueError(msg)
        return self


class _Preference(_Strict):
    code: Code
    label: Text
    detail: Code
    for_words: list[Text] = Field(min_length=1)
    against_words: list[Text]
    against_if_number: bool
    points: Points
    not_checked: Points


class _FamilyPrice(_Strict):
    document_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    discount_by_members: dict[Annotated[int, Field(ge=2)], Percent] = Field(min_length=1)


class _Suggestions(_Strict):
    version: Text
    most_suggested: int = Field(ge=1)
    start_phrases: list[Text]
    skip_words: list[Text]
    questions: list[_Question] = Field(min_length=1)
    joining_age: dict[PersonKind, Code]
    single_type: Code
    family_type: Code
    budget_points: _BudgetPoints
    illness_wait: _IllnessWait
    preferences: list[_Preference]
    family_prices: dict[Slug, _FamilyPrice]

    @model_validator(mode="after")
    def _codes_once(self) -> Self:
        _unique([question.code for question in self.questions], "question codes")
        _unique([preference.code for preference in self.preferences], "preference codes")
        return self


FileT = TypeVar("FileT", bound=BaseModel)


class YamlPlanConfigLoader:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def load(self) -> PlanSettings:
        sources = _read(self._folder / SOURCES_FILE, _Sources)
        catalogue = _read(self._folder / CATALOGUE_FILE, _Catalogue)
        chat = _read(self._folder / CHAT_FILE, _Chat)
        suggestions = _read(self._folder / SUGGESTIONS_FILE, _Suggestions)
        with _named(CHAT_FILE):
            _check_chat(chat, sources, catalogue)
        with _named(SUGGESTIONS_FILE):
            _check_suggestions(suggestions, sources, catalogue)
        settings = _to_settings(sources, catalogue, chat, suggestions)
        logger.info(
            "Plan settings loaded",
            extra={CONTEXT_KEY: {"version": settings.version, "plans": len(settings.plans)}},
        )
        return settings


@contextmanager
def _named(file: str) -> Iterator[None]:
    """Say which file has the problem."""
    try:
        yield
    except ValueError as exc:
        msg = f"{file}: invalid plan settings ({exc})"
        raise ConfigurationError(msg) from exc


def _read(path: Path, model: type[FileT]) -> FileT:
    try:
        return model.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except OSError as exc:
        msg = f"{path.name}: cannot be read ({exc.strerror})"
        raise ConfigurationError(msg) from exc
    except yaml.YAMLError as exc:
        msg = f"{path.name}: is not valid YAML"
        raise ConfigurationError(msg) from exc
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        msg = f"{path.name}: invalid plan settings ({problems})"
        raise ConfigurationError(msg) from exc


def _check_chat(chat: _Chat, sources: _Sources, catalogue: _Catalogue) -> None:
    """Every plan and insurer can be recognised, and nothing unknown is named."""
    codes = [detail.code for group in catalogue.groups for detail in group.details]
    _known(chat.detail_words, codes, "detail_words")
    for what, named, used in (
        ("plan_names", chat.plan_names, [plan.id for plan in sources.plans]),
        ("insurer_names", chat.insurer_names, [plan.insurer for plan in sources.plans]),
    ):
        _known(named, used, what)
        missing = sorted(set(used) - set(named))
        if missing:
            msg = f"{what} has no names for: {', '.join(missing)}"
            raise ValueError(msg)


def _check_suggestions(suggestions: _Suggestions, sources: _Sources, catalogue: _Catalogue) -> None:
    codes = [detail.code for group in catalogue.groups for detail in group.details]
    _known(suggestions.joining_age.values(), codes, "joining_age")
    _known([suggestions.illness_wait.detail], codes, "illness_wait")
    _known((preference.detail for preference in suggestions.preferences), codes, "preferences")
    families = [family.code for family in catalogue.filters.families]
    _known([suggestions.single_type, suggestions.family_type], families, "single_type, family_type")
    _known(suggestions.family_prices, [plan.id for plan in sources.plans], "family_prices")


def _unique(values: list[str], what: str) -> None:
    repeated = sorted({value for value in values if values.count(value) > 1})
    if repeated:
        msg = f"{what} used twice: {', '.join(repeated)}"
        raise ValueError(msg)


def _known(values: Iterable[str], allowed: Iterable[str], what: str) -> None:
    unknown = sorted(set(values) - set(allowed))
    if unknown:
        msg = f"{what} use unknown names: {', '.join(unknown)}"
        raise ValueError(msg)


def _to_settings(
    sources: _Sources, catalogue: _Catalogue, chat: _Chat, suggestions: _Suggestions
) -> PlanSettings:
    return PlanSettings(
        version=f"{sources.version}{VERSION_SEPARATOR}{catalogue.version}",
        allowed_hosts=frozenset(sources.allowed_hosts),
        plans={
            plan.id: PlanSource(
                id=plan.id,
                insurer=plan.insurer,
                name=plan.name,
                documents=tuple(PlanDocumentSource(**d.model_dump()) for d in plan.documents),
                price_tables=tuple(PriceTableSource(**t.model_dump()) for t in plan.price_tables),
            )
            for plan in sources.plans
        },
        stale_after_days=catalogue.stale_after_days,
        blank_values=tuple(catalogue.blank_value_patterns),
        words_with_lost_letters=frozenset(w.lower() for w in catalogue.words_with_lost_letters),
        card=PlanCardSettings(
            example_age=catalogue.card.example_age,
            example_cover=catalogue.card.example_cover,
            waiting=catalogue.card.waiting,
            highlights=tuple(catalogue.card.highlights),
        ),
        filters=PlanFilterSettings(
            cover_at_least=tuple(catalogue.filters.cover_at_least),
            cover_detail=catalogue.filters.cover_detail,
            family_detail=catalogue.filters.family_detail,
            families=tuple(
                FamilyOption(f.code, f.label, tuple(word.lower() for word in f.words))
                for f in catalogue.filters.families
            ),
        ),
        groups=tuple(
            PlanDetailGroup(
                code=group.code,
                title=group.title,
                search_words=tuple(word.lower() for word in group.search_words),
                details=tuple(PlanDetail(**d.model_dump()) for d in group.details),
            )
            for group in catalogue.groups
        ),
        chat=PlanChatSettings(
            plans_per_question=chat.plans_per_question,
            passages_per_question=chat.passages_per_question,
            price_words=tuple(chat.price_words),
            search_topics=tuple(SearchTopic(t.search, tuple(t.words)) for t in chat.search_topics),
            urgent_help=tuple(UrgentHelp(h.need, h.number) for h in chat.urgent_help),
            urgent_leave_out=tuple(chat.urgent_leave_out),
            compare_words=tuple(chat.compare_words),
            name_match_threshold=chat.name_match_threshold,
            exact_below_letters=chat.exact_below_letters,
            everyday_words=frozenset(word.lower() for word in chat.everyday_words),
            plan_names={plan: tuple(names) for plan, names in chat.plan_names.items()},
            insurer_names={insurer: tuple(n) for insurer, n in chat.insurer_names.items()},
            claim_page_words=tuple(chat.claim_page_words),
            other_plans=OtherPlansWords(
                other=tuple(chat.other_plans.other),
                between=frozenset(word.lower() for word in chat.other_plans.between),
                plans=tuple(chat.other_plans.plans),
                alone=tuple(chat.other_plans.alone),
            ),
            detail_words={code: tuple(words) for code, words in chat.detail_words.items()},
            never_say=tuple(chat.never_say),
            never_say_except=tuple(chat.never_say_except),
            ask_words=tuple(chat.ask_words),
            never_promise=tuple(chat.never_promise),
        ),
        suggestions=_suggestion_settings(suggestions, catalogue.filters.family_detail),
    )


def _suggestion_settings(file: _Suggestions, family_detail: str) -> SuggestionSettings:
    return SuggestionSettings(
        most_suggested=file.most_suggested,
        start_phrases=tuple(file.start_phrases),
        skip_words=tuple(file.skip_words),
        questions=tuple(NeedsQuestion(q.code, q.text, frozenset(q.asks)) for q in file.questions),
        joining_age=file.joining_age,
        family_detail=family_detail,
        single_type=file.single_type,
        family_type=file.family_type,
        budget_points=BudgetPoints(**file.budget_points.model_dump()),
        illness_wait=IllnessWaitPoints(
            detail=file.illness_wait.detail,
            steps=tuple(WaitStep(s.up_to_months, s.points) for s in file.illness_wait.steps),
            not_checked=file.illness_wait.not_checked,
        ),
        preferences=tuple(
            Preference(
                code=p.code,
                label=p.label,
                detail=p.detail,
                for_words=tuple(p.for_words),
                against_words=tuple(p.against_words),
                against_if_number=p.against_if_number,
                points=p.points,
                not_checked=p.not_checked,
            )
            for p in file.preferences
        ),
        family_prices={
            plan: FamilyPriceRule(**rule.model_dump()) for plan, rule in file.family_prices.items()
        },
    )
