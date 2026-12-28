"""Settings of the plan catalogue (``config/plans/*.yaml``): which plans, what is read about them,
and how they are shown. Business content lives in those files, never in code."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.domain.plan_mentions import OtherPlansWords
from app.domain.plan_needs import Need, PersonKind


@dataclass(frozen=True, slots=True)
class PlanDocumentSource:
    key: str
    title: str
    url: str
    read_details: bool


@dataclass(frozen=True, slots=True)
class PriceTableSource:
    document: str
    label: str
    applies_to: str
    gst_included: bool | None  # None: the document does not say
    start_after: str
    table_on_page: int | None = None  # which table, on a page whose titles are out of order
    columns: tuple[int, int] | None = None  # first and last, in a table of several products
    text_down_columns: bool = False  # the file's text runs down the columns, not along the rows


@dataclass(frozen=True, slots=True)
class PlanSource:
    id: str
    insurer: str
    name: str
    documents: tuple[PlanDocumentSource, ...]
    price_tables: tuple[PriceTableSource, ...]


@dataclass(frozen=True, slots=True)
class PlanDetail:
    code: str
    label: str
    describe: str  # tells the model what to look for
    most: int  # how many values are kept
    refuse_if_quoted: tuple[str, ...] = ()  # words in the insurer's sentence that rule a value out
    page_words: tuple[str, ...] = ()  # the page that has these most is always sent to the model
    say_first_if_quoted: Mapping[str, str] = field(default_factory=dict)  # quoted words: our words
    say_first_unless_quoted: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PlanDetailGroup:
    code: str
    title: str
    search_words: tuple[str, ...]
    details: tuple[PlanDetail, ...]


@dataclass(frozen=True, slots=True)
class FamilyOption:
    code: str
    label: str
    words: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlanCardSettings:
    example_age: int
    example_cover: int
    waiting: str
    highlights: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PlanFilterSettings:
    cover_at_least: tuple[int, ...]
    cover_detail: str
    family_detail: str
    families: tuple[FamilyOption, ...]


@dataclass(frozen=True, slots=True)
class SearchTopic:
    """Something people ask about that is not one of the details read from the documents."""

    search: str  # searched for in the documents
    words: tuple[str, ...]  # recognise it in a question and in a passage


@dataclass(frozen=True, slots=True)
class UrgentHelp:
    need: str
    number: str


@dataclass(frozen=True, slots=True)
class PlanChatSettings:
    """How the chatbot recognises plans and chooses what to read (``config/plans/chat.yaml``)."""

    plans_per_question: int
    passages_per_question: int  # shared by the plans it is about
    name_match_threshold: float
    exact_below_letters: int  # shorter names must be typed exactly
    everyday_words: frozenset[str]  # lower case; never taken for a misspelled name
    plan_names: Mapping[str, tuple[str, ...]]  # by plan id
    insurer_names: Mapping[str, tuple[str, ...]]  # by insurer
    claim_page_words: tuple[str, ...]
    other_plans: OtherPlansWords
    detail_words: Mapping[str, tuple[str, ...]]  # by detail code
    price_words: tuple[str, ...]
    compare_words: tuple[str, ...]
    search_topics: tuple[SearchTopic, ...]
    urgent_help: tuple[UrgentHelp, ...]
    urgent_leave_out: tuple[str, ...]  # sentences with these are cut from an urgent reply
    never_say: tuple[str, ...]
    never_say_except: tuple[str, ...]  # harmless phrases that have a word of never_say
    ask_words: tuple[str, ...]  # after these a name only says whom to ask
    never_promise: tuple[str, ...]  # nor these, in a reply without a source


@dataclass(frozen=True, slots=True)
class NeedsQuestion:
    code: str
    text: str
    asks: frozenset[Need]


@dataclass(frozen=True, slots=True)
class BudgetPoints:
    within: int
    within_in_some_areas: int
    not_checked: int
    over: int


@dataclass(frozen=True, slots=True)
class WaitStep:
    up_to_months: int
    points: int


@dataclass(frozen=True, slots=True)
class IllnessWaitPoints:
    detail: str
    steps: tuple[WaitStep, ...]  # shortest first; a longer wait gets no points
    not_checked: int


@dataclass(frozen=True, slots=True)
class Preference:
    code: str
    label: str
    detail: str
    for_words: tuple[str, ...]
    against_words: tuple[str, ...]  # these win when both are present
    against_if_number: bool  # a number in the insurer's words, such as "20%", is also against
    points: int
    not_checked: int


@dataclass(frozen=True, slots=True)
class FamilyPriceRule:
    """How the insurer says a family's price is worked out."""

    document_hash: str  # the file the rule was read from; a changed file must be read again
    # Percent off the sum of all members' prices; the largest number of members also for more.
    discount_by_members: Mapping[int, int]


@dataclass(frozen=True, slots=True)
class SuggestionSettings:
    """How plans are suggested (``config/plans/suggestions.yaml``)."""

    most_suggested: int
    start_phrases: tuple[str, ...]
    skip_words: tuple[str, ...]
    questions: tuple[NeedsQuestion, ...]
    joining_age: Mapping[PersonKind, str]  # detail codes
    family_detail: str
    single_type: str  # codes of the family options in catalogue.yaml
    family_type: str
    budget_points: BudgetPoints
    illness_wait: IllnessWaitPoints
    preferences: tuple[Preference, ...]
    family_prices: Mapping[str, FamilyPriceRule]  # by plan id


@dataclass(frozen=True, slots=True)
class PlanSettings:
    version: str  # of sources.yaml and catalogue.yaml: a change makes plans be read again
    allowed_hosts: frozenset[str]
    plans: Mapping[str, PlanSource]  # in file order
    stale_after_days: int
    blank_values: tuple[re.Pattern[str], ...]
    words_with_lost_letters: frozenset[str]  # lower case; see domain/lost_letters.py
    card: PlanCardSettings
    filters: PlanFilterSettings
    groups: tuple[PlanDetailGroup, ...]
    chat: PlanChatSettings
    suggestions: SuggestionSettings
