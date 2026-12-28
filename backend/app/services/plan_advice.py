"""Suggesting plans in the chat: ask what the visitor needs, then let the rules choose.

The model only reads the visitor's words. What it returns is used only if it is really in the
message. Code decides the next question, the plans, their order and their prices.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict, Field

from app.core.logging import CONTEXT_KEY
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from app.domain.evidence import normalise, numbers_in
from app.domain.plan_config import PlanSettings
from app.domain.plan_mentions import contains_phrase, words_in
from app.domain.plan_needs import Person, PersonKind, PlanNeeds
from app.domain.plan_suggestions import (
    PlanAdvice,
    PlanCandidate,
    PlanStatement,
    PricedTable,
    choose_plans,
)
from app.domain.plan_values import cover_amounts, rupees_in
from app.domain.ports import AIService
from app.services.chat_answering import NOTHING, CheckedAnswer
from app.services.model_output import validated_output
from app.services.plan_catalogue import PlanCatalogueService, PlanPage
from app.services.plan_evidence import source_link

logger = logging.getLogger(__name__)

MONTHS_A_YEAR: Final = 12
OLDEST: Final = 120
MOST_PEOPLE: Final = 20  # more than any family policy; guards against nonsense output


class _Kind(StrEnum):
    NEEDS = "NEEDS"
    OTHER = "OTHER"


class _Per(StrEnum):
    YEAR = "YEAR"
    MONTH = "MONTH"


class _Person(BaseModel):
    model_config = ConfigDict(extra="ignore")

    who: PersonKind
    age: int | None = None


class _Reading(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: _Kind
    people: list[_Person] | None = Field(default=None, max_length=MOST_PEOPLE)
    cover: str | None = None
    budget: str | None = None
    budget_per: _Per | None = None
    illness: bool | None = None
    preferences: list[str] | None = None


class PlanAdvisor:
    def __init__(
        self,
        settings: PlanSettings,
        catalogue: PlanCatalogueService,
        ai: Callable[[], AIService],
    ) -> None:
        self._settings = settings
        self._rules = settings.suggestions
        self._catalogue = catalogue
        self._ai = ai

    def reply(
        self,
        message: str,
        earlier: Sequence[ChatMessage],
        answer: Callable[[], CheckedAnswer],
    ) -> CheckedAnswer:
        """Continue or start a suggestion; ``answer`` handles every other message, and all messages
        while no plan is published."""
        before = next((m.advice for m in reversed(earlier) if m.advice is not None), None)
        if not self._catalogue.list_pages():
            checked = answer()
            if checked.outcome is ChatOutcome.PLAN_CHOICE:
                return CheckedAnswer(ChatOutcome.NO_PLANS)
            return checked
        last = earlier[-1].advice if earlier else None
        question = last if last is not None and last.question_code is not None else None
        if question is not None or contains_phrase(message, self._rules.start_phrases):
            told = self._read_needs(message, before, question)
            return answer() if told is None else self._next_step(before, told, question)
        checked = answer()
        if checked.outcome is not ChatOutcome.PLAN_CHOICE:
            return checked
        told = self._read_needs(message, before, None)
        return self._next_step(before, told or PlanNeeds(), None)

    # ------------------------------------------------------------ what the visitor told

    def _read_needs(
        self, message: str, before: PlanAdvice | None, question: PlanAdvice | None
    ) -> PlanNeeds | None:
        """New needs in the message; None if it is about something else. ``question`` is the step
        whose question the visitor may be answering."""
        if question is not None and words_in(message) in map(words_in, self._rules.skip_words):
            return PlanNeeds()
        known = PlanNeeds() if before is None else before.needs
        output = self._ai().generate_json(
            PromptName.READ_PLAN_NEEDS,
            {
                "preferences": "\n".join(f"{p.code}: {p.label}" for p in self._rules.preferences)
                or NOTHING,
                "known": _known_people(known) or NOTHING,
                "asked": (question.question if question else None) or NOTHING,
                "message": message,
            },
        )
        reading = validated_output(_Reading, output, "reading of the message")
        return None if reading.kind is _Kind.OTHER else self._checked_needs(reading, message, known)

    def _checked_needs(self, reading: _Reading, message: str, known: PlanNeeds) -> PlanNeeds:
        """The needs of the model's reading that the message really states."""
        cover = _amounts(reading.cover, message)
        budget = _amounts(reading.budget, message)
        months = MONTHS_A_YEAR if reading.budget_per is _Per.MONTH else 1
        codes = {preference.code for preference in self._rules.preferences}
        return PlanNeeds(
            people=_people(reading.people or [], message, known),
            cover=cover[0] if cover else None,  # "10 to 15 lakh": at least 10
            budget=budget[-1] * months if budget else None,  # "15 to 20 thousand": at most 20
            illness=reading.illness,
            preferences=tuple(code for code in reading.preferences or [] if code in codes),
        )

    # ------------------------------------------------------------ the next step

    def _next_step(
        self, before: PlanAdvice | None, told: PlanNeeds, answered: PlanAdvice | None
    ) -> CheckedAnswer:
        """The next open question, or the plans that fit. ``answered`` is the step whose question
        this message dealt with."""
        needs = told if before is None else before.needs.updated(told)
        asked = () if before is None else before.asked
        if answered is not None and answered.question_code is not None:
            asked = (*asked, answered.question_code)
        for question in self._rules.questions:
            if question.code not in asked and not question.asks <= needs.told():
                advice = PlanAdvice(needs, asked, question.code, question.text)
                return CheckedAnswer(ChatOutcome.ASK_NEEDS, advice=advice)
        if not needs.told():  # every question was skipped: there is nothing to go by
            return CheckedAnswer(ChatOutcome.PLAN_CHOICE, plan_ids=())
        return self._suggest(needs, asked)

    def _suggest(self, needs: PlanNeeds, asked: tuple[str, ...]) -> CheckedAnswer:
        choice = choose_plans(
            needs,
            [self._candidate(page) for page in self._catalogue.list_pages()],
            self._rules,
            self._settings.card.example_cover,
        )
        advice = PlanAdvice(
            needs,
            asked,
            plans=choice.plans,
            fitting=choice.fitting,
            ruled_out_by=choice.ruled_out_by,
        )
        outcome = ChatOutcome.SUGGESTED if choice.plans else ChatOutcome.NO_PLAN_FITS
        logger.info(
            "Plans suggested",
            extra={CONTEXT_KEY: {"fitting": choice.fitting, "shown": len(choice.plans)}},
        )
        return CheckedAnswer(
            outcome, plan_ids=tuple(plan.plan_id for plan in choice.plans), advice=advice
        )

    def _candidate(self, page: PlanPage) -> PlanCandidate:
        content, plan = page.version.content, page.summary
        statements: dict[str, PlanStatement] = {}
        for fact in content.facts:
            source = source_link(page, fact.document, fact.page)
            stated = statements.get(fact.code)
            text = fact.value if stated is None else f"{stated.text}; {fact.value}"
            statements[fact.code] = PlanStatement(text, stated.source if stated else source)
        covers = statements.get(self._settings.filters.cover_detail)
        rule = self._rules.family_prices.get(plan.id)
        hashes = frozenset(document.content_hash for document in content.documents)
        if rule is not None and rule.document_hash not in hashes:
            logger.warning(
                "Family price rule is for an older document", extra={CONTEXT_KEY: {"plan": plan.id}}
            )
        return PlanCandidate(
            plan.id,
            plan.name,
            plan.insurer,
            plan.covers,
            plan.families,
            statements,
            tuple(
                PricedTable(table, source_link(page, table.document, table.page))
                for table in content.price_tables
            ),
            hashes,
            covers_complete=covers is None or bool(cover_amounts(covers.text)),
        )


def _people(read: Sequence[_Person], message: str, known: PlanNeeds) -> tuple[Person, ...]:
    """An age counts only if it is written in the message or was known before."""
    written = numbers_in(message) | {str(p.age) for p in known.people if p.age is not None}
    return tuple(
        Person(person.who, person.age if _is_told(person, written) else None) for person in read
    )


def _is_told(person: _Person, written: set[str]) -> bool:
    if person.age is None or not 0 <= person.age <= OLDEST:
        return False
    # A baby's age is written in months or not as a number at all.
    return str(person.age) in written or (person.age == 0 and person.who is PersonKind.CHILD)


def _amounts(words: str | None, message: str) -> tuple[int, ...]:
    """Rupees in words copied from the message; none if they are not really there."""
    if not words or normalise(words) not in normalise(message):
        return ()
    return rupees_in(words)


def _known_people(needs: PlanNeeds) -> str:
    return ", ".join(
        f"{person.kind.value} {'age not known' if person.age is None else person.age}"
        for person in needs.people
    )
