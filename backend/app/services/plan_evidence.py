"""What the chat may use to answer a question about the plans on the website.

Code decides which plans a question is about: those it names, else the plan open on the page, else
those discussed just before. Only approved plans are used. For the plans in question the model gets
everything read from their documents and passages found in them; if it is about prices, or asks for
some details of several plans, only what its words point to. The other plans are used only for a
question about plans in general, with what its words point to: details, prices, or excerpts found
by searching the documents of every plan. "Any other plan?" is such a question too, also with one
plan open: it is about what was asked before, else about the details on the plan cards. This keeps
requests small: free AI services refuse large ones.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import islice
from typing import Final

from app.domain.entities import ChatMessage
from app.domain.plan_config import PlanSettings, SearchTopic
from app.domain.plan_mentions import (
    NameMatching,
    asks_about_others,
    contains_like,
    contains_phrase,
    excerpt_about,
    words_in,
)
from app.domain.plan_values import ages_in, cover_amounts, cover_text
from app.domain.plans import PlanSourceRef, PlanVersion, PriceTable
from app.services.chat_context import NO_ASKED_PLANS, AskedPlans, EvidenceItem
from app.services.chat_wording import indian_digits
from app.services.document_text import page_label
from app.services.plan_catalogue import PlanCatalogueService, PlanPage
from app.services.plan_index import PlanDocumentIndex
from app.services.plan_names import PlanRecogniser

MOST_AGES: Final = 4  # price rows given for one question
OVERVIEW_REF: Final = "LIST"
GAPS_REF: Final = "GAPS"
# Around a topic's words in a passage: enough to see what the insurer says about it.
EXCERPT_CHARS_BEFORE: Final = 120
EXCERPT_CHARS_AFTER: Final = 300
SHORTEST_KEY_WORD: Final = 4  # letters; leaves out "is", "the" and the like
TOPIC_PASSAGES_READ: Final = 10  # passages of a plan looked through for a topic's words
NO_PRICES: Final = (
    "The insurer's documents have no price table that could be read, so the price is not known "
    "here. The insurer gives a quote."
)


@dataclass(frozen=True, slots=True)
class PlanEvidence:
    about: tuple[str, ...]  # ids of the plans in question; empty: the plans in general
    overview: EvidenceItem  # how many plans the website has, and their names
    items: tuple[EvidenceItem, ...]
    links: tuple[PlanSourceRef, ...]  # documents of the plans in question
    asked_plans: AskedPlans = NO_ASKED_PLANS


class PlanEvidenceService:
    def __init__(
        self,
        settings: PlanSettings,
        catalogue: PlanCatalogueService,
        index: PlanDocumentIndex,
        recogniser: PlanRecogniser,
    ) -> None:
        self._settings = settings
        self._catalogue = catalogue
        self._index = index
        self._recogniser = recogniser

    def concerns_plans(self, question: str, earlier: Sequence[ChatMessage]) -> bool:
        """On a claim's page: is this about plans on the website, or could it be?"""
        return bool(
            contains_phrase(question, self._settings.chat.claim_page_words)
            or self._recogniser.mentioned(question)
            or (earlier and earlier[-1].plan_ids)
        )

    def collect(
        self,
        question: str,
        open_plan: str | None,
        earlier: Sequence[ChatMessage],
        *,
        beside_claim: bool = False,
    ) -> PlanEvidence | None:
        """None if no plan is published. ``beside_claim``: only what is asked about and fewer
        passages, as the request also has the claim's data."""
        pages = {page.summary.id: page for page in self._catalogue.list_pages()}
        if not pages:
            return None
        named = self._recogniser.mentioned(question)
        before = next((m.plan_ids for m in reversed(earlier) if m.plan_ids), ())
        opened = () if open_plan is None else (open_plan,)
        about = _published(named or opened or before, pages)
        comparing = len(named) == 1 and self._is_like(question, self._settings.chat.compare_words)
        # "Compare it with ...": the plan meant by "it" is the open one or the one before.
        about_all = _published((*about, *opened, *before), pages) if comparing else about
        in_general = not about or self._asks_about_plans(question)
        # "Any other plan?" while one is open or discussed: every plan counts, not only that one.
        beyond = in_general and bool(about) and not named and not beside_claim
        questions = self._questions_before(question, earlier, look_back=beyond)
        ages = self._ages(question, questions)
        in_context = " ".join((*questions, question))
        queries = (question, in_context)
        subject_in = question if beyond and self._has_subject(question) else in_context
        details = self._details_asked(subject_in)
        topics = self._topics_asked(subject_in)
        price_asked = self._is_price_question(subject_in)
        # A detail of the plans in general; for prices, a list of the lowest few is an answer too.
        every_plan = (beyond or not about) and bool(details or topics) and not price_asked
        asked_ids = tuple(i for i in pages if every_plan and i not in about)
        asked_plans = AskedPlans(asked_ids, one_is_enough=beyond)
        # Only the question's own words narrow what is sent: after a price question, "tell me about
        # this plan" still gets everything.
        prices_first = self._is_price_question(question)
        only_asked = (
            beyond
            or prices_first
            or (
                (len(about_all) > 1 or in_general or beside_claim)
                and bool(self._details_asked(question) or self._topics_asked(question))
            )
        )
        most = self._settings.chat.plans_per_question
        chosen = about_all
        if len(about_all) > most and not only_asked:
            # Too many to send everything. Those only discussed before (after "which plans ...?")
            # are left out: "thanks" is not about them.
            chosen = about_all[:most] if named else ()
        covers = cover_amounts(in_context) or (self._settings.card.example_cover,)
        passages = self._passages_each(len(chosen), few=beside_claim or beyond)
        if beyond and self._has_subject(subject_in):
            passages = 0  # one plan's passages would outweigh the other plans
        elif beyond:
            details = self._card_details()
        every_cover_of_chosen = prices_first and not beyond and len(chosen) <= most
        items: list[EvidenceItem] = []
        gaps: dict[str, list[str]] = {}
        for number, (plan_id, page) in enumerate(pages.items(), start=1):
            writer = _ItemWriter(f"PLAN{number}", page, self._recogniser.full_name(plan_id))
            if plan_id in chosen and not only_asked:
                items += [*writer.facts(None), *writer.prices(ages, covers), *writer.missing()]
            elif plan_id in chosen or in_general:
                every_cover = every_cover_of_chosen and plan_id in chosen
                prices = writer.prices(ages, covers, all_in_first=every_cover)
                excerpts, not_found = self._about_topics(writer, page.version, topics)
                items += [*writer.facts(details), *(prices if price_asked else ()), *excerpts]
                for label in (*writer.missing_labels(details), *not_found):
                    gaps.setdefault(label, []).append(writer.full_name)
            if plan_id in chosen:
                items += self._passages(writer, page.version, queries, passages)
        items += _gaps_item(gaps)
        links = tuple(link for i in about for link in _document_links(pages[i]) if not beyond)
        return PlanEvidence(
            about, self._overview(pages, open_plan), tuple(items), links, asked_plans
        )

    def _asks_about_plans(self, question: str) -> bool:
        """Whether the question is about plans in general, or others than the one discussed."""
        chat = self._settings.chat
        return self._is_like(question, chat.claim_page_words) or asks_about_others(
            question, chat.other_plans, self._matching()
        )

    def _questions_before(
        self, question: str, earlier: Sequence[ChatMessage], *, look_back: bool
    ) -> list[str]:
        """The question before. With ``look_back``, if this one names no detail ("any other plan
        with this?"), the latest one that does."""
        if look_back and not self._has_subject(question):
            with_subject = (m.question for m in reversed(earlier) if self._has_subject(m.question))
            return list(islice(with_subject, 1))
        return [m.question for m in earlier[-1:]]

    def _has_subject(self, text: str) -> bool:
        return bool(
            self._details_asked(text) or self._topics_asked(text) or self._is_price_question(text)
        )

    def _card_details(self) -> frozenset[str]:
        """What a plan's card shows, and whom the plan is for."""
        card, filters = self._settings.card, self._settings.filters
        return frozenset(
            {card.waiting, *card.highlights, filters.cover_detail, filters.family_detail}
        )

    def _passages_each(self, plans: int, *, few: bool) -> int:
        """How many passages to send for each of this many plans."""
        chat = self._settings.chat
        if plans > (1 if few else chat.plans_per_question):
            return 0
        return 1 if few else max(1, chat.passages_per_question // max(1, plans))

    def _details_asked(self, text: str) -> frozenset[str]:
        words_by_code = self._settings.chat.detail_words
        return frozenset(
            code for code, words in words_by_code.items() if self._is_like(text, words)
        )

    def _topics_asked(self, text: str) -> list[SearchTopic]:
        topics = self._settings.chat.search_topics
        return [topic for topic in topics if self._is_like(text, topic.words)]

    def _is_price_question(self, text: str) -> bool:
        return self._is_like(text, self._settings.chat.price_words)

    def _is_like(self, text: str, phrases: Iterable[str]) -> bool:
        return contains_like(text, phrases, self._matching())

    def _matching(self) -> NameMatching:
        chat = self._settings.chat
        return NameMatching(chat.name_match_threshold, chat.exact_below_letters)

    def _overview(self, by_id: Mapping[str, PlanPage], open_plan: str | None) -> EvidenceItem:
        """How many plans there are, their names, what can be asked about them, and which one the
        user is looking at."""
        pages = by_id.values()
        names_by_insurer: dict[str, list[str]] = {}
        for page in pages:
            names_by_insurer.setdefault(page.summary.insurer, []).append(page.summary.name)
        plans = sum(map(len, names_by_insurer.values()))
        names = "; ".join(f"{who}: {', '.join(names)}" for who, names in names_by_insurer.items())
        opened = (
            f' The user has the page of {self._recogniser.full_name(open_plan)} open: "this plan".'
            if open_plan is not None and open_plan in by_id
            else ""
        )
        labels = ", ".join(d.label for group in self._settings.groups for d in group.details)
        return EvidenceItem(
            OVERVIEW_REF,
            f"Plans on this website: {plans}. Insurers: {len(names_by_insurer)}. {names}. "
            f"Details that can be asked about: {labels}, price.{opened}",
        )

    def _ages(self, question: str, before: Iterable[str]) -> tuple[int, ...]:
        """Ages in the question, else in the one before, else the example age of the cards."""
        for text in (question, *before):
            if found := ages_in(text):
                return found[:MOST_AGES]
        return (self._settings.card.example_age,)

    def _passages(
        self, writer: _ItemWriter, version: PlanVersion, queries: Sequence[str], limit: int
    ) -> list[EvidenceItem]:
        """Passages found for the queries; the first one is the question itself."""
        plan = self._settings.plans[version.plan_id]
        return [
            replace(
                writer.item(
                    f"D{number}",
                    f"{document.title} {page_label(chunk.page, chunk.section)}\n{chunk.text}",
                    document.key,
                    chunk.page,
                    clause=chunk.text,
                ),
                question_words=_words_found(queries[0], chunk.text, writer.full_name),
            )
            for number, (document, chunk) in enumerate(
                self._index.search(plan, version, queries, limit), start=1
            )
        ]

    def _about_topics(
        self, writer: _ItemWriter, version: PlanVersion, topics: Iterable[SearchTopic]
    ) -> tuple[list[EvidenceItem], list[str]]:
        """What the plan's documents say about each topic, and the topics they do not mention. An
        excerpt is short and has the topic's words, so citing it needs no quote."""
        plan = self._settings.plans[version.plan_id]
        items: list[EvidenceItem] = []
        not_found: list[str] = []
        for topic in topics:
            passages = self._index.search(plan, version, (topic.search,), TOPIC_PASSAGES_READ)
            for document, chunk in passages:
                excerpt = excerpt_about(
                    chunk.text, topic.words, EXCERPT_CHARS_BEFORE, EXCERPT_CHARS_AFTER
                )
                if excerpt is not None:
                    ref = f"T{len(items) + 1}"
                    text = f"{document.title} {page_label(chunk.page)}\n{excerpt}"
                    items.append(writer.item(ref, text, document.key, chunk.page))
                    break
            else:
                not_found.append(topic.words[0])
        return items, not_found


def _words_found(question: str, passage: str, plan_name: str) -> tuple[str, ...]:
    """The question's words that a passage has, without those of the plan's name."""
    telling = set(words_in(passage)) - set(words_in(plan_name))
    words = dict.fromkeys(words_in(question))
    return tuple(word for word in words if word in telling and len(word) >= SHORTEST_KEY_WORD)


def _gaps_item(gaps: dict[str, list[str]]) -> list[EvidenceItem]:
    """Which plans' documents do not state what was asked."""
    if not gaps:
        return []
    listed = " ".join(f"{label}: {', '.join(names)}." for label, names in gaps.items())
    text = f"Not found when these plans' documents were read or searched. {listed}"
    return [EvidenceItem(GAPS_REF, text)]


class _ItemWriter:
    """Items of one plan; each says whose fact it is and where it was read."""

    def __init__(self, prefix: str, page: PlanPage, full_name: str) -> None:
        self._prefix = prefix
        self._page = page
        self.full_name = full_name

    def item(
        self, ref: str, text: str, document: str, page: int | None, clause: str | None = None
    ) -> EvidenceItem:
        return EvidenceItem(
            f"{self._prefix}-{ref}",
            f"{self.full_name}. {text}",
            clause=clause,
            plan_id=self._page.summary.id,
            plan_sources=(source_link(self._page, document, page),),
        )

    def facts(self, codes: frozenset[str] | None) -> list[EvidenceItem]:
        """All details that were found, or only those with these codes."""
        found = (
            (detail.label, fact)
            for group in self._page.groups
            for detail in group.details
            for fact in detail.facts
        )
        return [
            self.item(f"F{number}", f"{label}: {fact.value}", fact.document, fact.page)
            for number, (label, fact) in enumerate(found, start=1)
            if codes is None or fact.code in codes
        ]

    def missing_labels(self, codes: frozenset[str] | None = None) -> list[str]:
        """Details that were not found: all of them, or only those with these codes."""
        return [
            detail.label
            for group in self._page.groups
            for detail in group.details
            if not detail.facts and (codes is None or detail.code in codes)
        ]

    def missing(self) -> list[EvidenceItem]:
        labels = self.missing_labels()
        if not labels:
            return []
        text = f"Not found when the insurer's documents were read: {', '.join(labels)}."
        return [self.item("MISSING", text, self._first_document(), None)]

    def prices(
        self, ages: Sequence[int], covers: Sequence[int], *, all_in_first: bool = False
    ) -> list[EvidenceItem]:
        """Prices at these ages for the cover amounts nearest to ``covers``. The first table, which
        the plan's card uses, can have every cover amount."""
        tables = self._page.version.content.price_tables
        if not tables:
            return [self.item("PRICE", NO_PRICES, self._first_document(), None)]
        return [
            self.item(
                f"PRICE{number}",
                price_text(table, ages, None if all_in_first and number == 1 else covers),
                table.document,
                table.page,
            )
            for number, table in enumerate(tables, start=1)
        ]

    def _first_document(self) -> str:
        return self._page.version.content.documents[0].key


GST_TEXTS: Final = {
    True: "GST is included",
    False: "GST is not included",
    None: "The document does not say whether GST is included",
}


def price_text(table: PriceTable, ages: Iterable[int], covers: Sequence[int] | None = None) -> str:
    left_out = "" if covers is None else " Prices for other cover amounts are not listed here."
    return (
        f'Yearly price from the table "{table.label}" for: {table.applies_to}. '
        f"{GST_TEXTS[table.gst_included]}. "
        f"{' '.join(_price_row(table, age, covers) for age in ages)}{left_out}"
    )


def _price_row(table: PriceTable, age: int, covers: Sequence[int] | None) -> str:
    amounts = {c: amount for c in table.covers if (amount := table.amount(age, c)) is not None}
    if covers is not None and amounts:
        nearest = {min(amounts, key=lambda option: abs(option - wanted)) for wanted in covers}
        amounts = {cover: amount for cover, amount in amounts.items() if cover in nearest}
    offered = [
        f"{cover_text(cover)} ({indian_digits(str(cover))}) cover ₹{indian_digits(str(amount))}"
        for cover, amount in amounts.items()
    ]
    return f"Age {age}: {'; '.join(offered) if offered else 'no price in the table'}."


def _published(plan_ids: Iterable[str], pages: dict[str, PlanPage]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(plan_id for plan_id in plan_ids if plan_id in pages))


def _document_links(page: PlanPage) -> tuple[PlanSourceRef, ...]:
    return tuple(source_link(page, d.key, None) for d in page.version.content.documents)


def source_link(page: PlanPage, document_key: str, number: int | None) -> PlanSourceRef:
    document = next(d for d in page.version.content.documents if d.key == document_key)
    plan = page.summary
    return PlanSourceRef(plan.id, plan.name, plan.insurer, document.title, document.url, number)
