"""Answering a chat question from evidence ("code decides, AI explains"), for claims and plans.

An answer is shown only if every item it cites exists, every quote is really in the cited passage,
and every number in it comes from what it cites: numbers of a plan cannot support a statement about
the user's claim or about another plan. The question is no source either: "Is it 12 months?" cannot
make 12 a fact. The model also words the replies that cite nothing (a greeting, a refusal, "I did
not find that"): they may not judge, promise, or have a number that is not in the evidence. A
general explanation names no plan, and its sentences with numbers are cut. An urgent reply gives a
number to call, and its sentences about plans or cover are cut: nothing may delay or promise
anything then. "Not found" is questioned once if the passages have words of the question, and so is
a list that leaves out plans; they are shown if the model has nothing better. A reply that
fails is corrected by the model, under the same checks.
After two failed answers the model may only say that it could not confirm it. If even that fails,
the outcome is NOT_CONFIRMED, without its text.

What the documents leave open may be followed by a general explanation, in a paragraph of its own.
It cites nothing, so its sentences with a number, a plan, a judgement or a promise are cut, and all
of it if that is its first sentence.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, TypeVar

from pydantic import BaseModel, ConfigDict, field_validator

from app.core.errors import ExternalServiceError, InvalidInputError, InvalidModelOutputError
from app.core.logging import CONTEXT_KEY
from app.domain.entities import MODEL_WORDED_OUTCOMES, ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from app.domain.evidence import new_numbers, numbers_in, quote_in_text
from app.domain.plan_mentions import contains_phrase, without_phrases, words_before
from app.domain.plan_suggestions import PlanAdvice
from app.domain.plans import PlanSourceRef
from app.domain.ports import AIService
from app.domain.value_objects import SourceRef
from app.services.chat_context import ITEM_SEPARATOR, NO_ASKED_PLANS, AskedPlans, EvidenceItem
from app.services.chat_wording import readable
from app.services.model_output import validated_output
from app.services.plan_names import PlanRecogniser

logger = logging.getLogger(__name__)

NOTHING: Final = "(none)"
REF_BRACKETS: Final = "[] "
SHORTEST_LIST: Final = 3  # an answer about so many plans is a list
ANSWER_ATTEMPTS: Final = 3  # the first answer, one correction, and a last reply without facts
LAST_REPLY: Final = (
    'Do not choose "ANSWERED" again. Choose the kind for what you did not find: say honestly that '
    "the documents you have do not make this clear and what to ask the insurer, state no fact from "
    'them, and explain in "general" how this usually works.'
)
LOOK_AT_OTHERS: Final = (
    "The items do say something about this for other plans. Read the item of each plan again, then "
    'choose "ANSWERED" and name those that have it, or say that none of them does.'
)
WRONG_FORM: Final = (
    'It was not in the JSON shape asked for: "lines" is a list of plain texts, and each citation '
    'is an object with "ref" and "quote".'
)
# These may leave something open, which a general explanation can add to.
KINDS_WITH_GENERAL: Final = frozenset(
    {ChatOutcome.ANSWERED, ChatOutcome.NOT_IN_PLANS, ChatOutcome.NOT_IN_CASE}
)
# "40000.00" in the report and "40,000" in an answer are the same amount.
_SENTENCE_END = re.compile(r"(?<=[.!?\u0964])\s+")  # U+0964 ends a sentence in Hindi
_ZERO_PAISE = re.compile(r"(?<=\d)\.00(?![\d.])")

ItemT = TypeVar("ItemT")


@dataclass(frozen=True, slots=True)
class ChatLimits:
    question_max_chars: int
    context_messages: int  # earlier messages given to the model
    list_limit: int  # most messages returned for a case or conversation

    @property
    def remembered_messages(self) -> int:
        """At least one: a suggestion continues from the message before."""
        return max(self.context_messages, 1)

    def context(self, messages: Sequence[ChatMessage]) -> Sequence[ChatMessage]:
        """The ones the model may see."""
        return messages[-self.context_messages :] if self.context_messages else ()


@dataclass(frozen=True, slots=True)
class CheckedAnswer:
    outcome: ChatOutcome
    answer: str | None = None
    sources: tuple[SourceRef, ...] = ()
    plan_sources: tuple[PlanSourceRef, ...] = ()
    plan_ids: tuple[str, ...] = ()
    advice: PlanAdvice | None = None


class _Citation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    ref: str
    quote: str | None = None


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")

    kind: str  # checked against the kinds allowed, so that a wrong one can be corrected
    answer: str | None = None
    lines: list[str] | None = None  # of a list below the answer
    general: str | None = None  # how it usually works, where the items leave something open
    citations: list[_Citation] = []

    @field_validator("lines", mode="before")
    @classmethod
    def _one_text_each(cls, lines: object) -> object:
        """Small models write a line as {"plan": ..., "info": ...}: its texts make the line. A
        text that is a piece of JSON is no line."""
        if not isinstance(lines, list):
            return lines
        return [
            (
                ": ".join(str(part) for part in line.values() if part)
                if isinstance(line, dict)
                else line
            )
            for line in lines
            if not (isinstance(line, str) and line.lstrip().startswith("{"))
        ]

    def text(self) -> str:
        """The answer with its list. Asked to write both in one text, models leave the list out."""
        lines = (line.strip().removeprefix("- ") for line in self.lines or [])
        return "\n".join([(self.answer or "").strip(), *(f"- {line}" for line in lines if line)])


def valid_question(question: str, limits: ChatLimits) -> str:
    asked = question.strip()
    if not asked:
        msg = "The question is empty"
        raise InvalidInputError(msg)
    if len(asked) > limits.question_max_chars:
        msg = f"The question is longer than {limits.question_max_chars} characters"
        raise InvalidInputError(msg)
    return asked


def conversation_text(messages: Iterable[ChatMessage]) -> str:
    return (
        ITEM_SEPARATOR.join(
            f"User: {message.question}\n"
            f"Assistant: {message.answer or _advice_text(message.advice)}"
            f"{'' if message.answer or message.advice else f'({message.outcome.value})'}"
            for message in messages
        )
        or NOTHING
    )


def _advice_text(advice: PlanAdvice | None) -> str:
    if advice is None:
        return ""
    if advice.question is not None:
        return advice.question
    names = ", ".join(f"{plan.plan} ({plan.insurer})" for plan in advice.plans)
    return f"(showed plans that fit what the user told: {names or 'none'})"


class ChatAnswerer:
    def __init__(
        self,
        ai: Callable[[], AIService],  # built only to answer, so history works without an AI key
        quote_threshold: float,
        plans: PlanRecogniser,
    ) -> None:
        self._ai = ai
        self._threshold = quote_threshold
        self._plans = plans

    def answer(
        self,
        prompt: PromptName,
        variables: Mapping[str, str],
        items: Sequence[EvidenceItem],
        kinds: frozenset[ChatOutcome],
        asked_plans: AskedPlans = NO_ASKED_PLANS,
    ) -> CheckedAnswer:
        """Ask the model; ``variables`` are the prompt's own, except ``correction`` and
        ``urgent_help``. A list of plans that leaves out some of ``asked_plans``, or a hasty "not
        found", is questioned once, and shown if the model then has nothing better."""
        correction = NOTHING
        questioned: CheckedAnswer | None = None
        urgent_help = "\n".join(f"{h.need}: {h.number}" for h in self._plans.urgent_help)
        for attempt in range(1, ANSWER_ATTEMPTS + 1):
            try:
                reply = self._reply(
                    prompt, {**variables, "urgent_help": urgent_help, "correction": correction}
                )
            except ExternalServiceError as exc:
                if questioned is not None:
                    return questioned
                if attempt == ANSWER_ATTEMPTS or not isinstance(exc, InvalidModelOutputError):
                    raise
                correction = _correction([WRONG_FORM], None, attempt)
                continue
            allowed = kinds if attempt < ANSWER_ATTEMPTS else kinds - {ChatOutcome.ANSWERED}
            kind = next((k for k in allowed if k.value == reply.kind.strip().upper()), None)
            if kind is not None and kind not in MODEL_WORDED_OUTCOMES:
                return CheckedAnswer(kind)  # the caller takes over
            checked, problems = self._judged(kind, reply, items)
            if checked is not None:
                problems = self._questioned(checked, items, asked_plans) if attempt == 1 else []
                if not problems:
                    return checked if kind is ChatOutcome.ANSWERED else questioned or checked
                if not asked_plans.one_is_enough:  # else it may be wrong about the others
                    questioned = checked
            elif questioned is not None:
                return questioned
            logger.info(
                "Answer failed the evidence check",
                extra={CONTEXT_KEY: {"attempt": attempt, "problems": len(problems)}},
            )
            correction = _correction(problems, kind, attempt)
        return CheckedAnswer(ChatOutcome.NOT_CONFIRMED)

    def _judged(
        self,
        kind: ChatOutcome | None,
        reply: _Reply,
        items: Sequence[EvidenceItem],
    ) -> tuple[CheckedAnswer | None, list[str]]:
        """The answer as it is shown, or None and what is wrong with it."""
        if kind is None:
            return None, [f'"{reply.kind}" is not one of the kinds listed.']
        answer = self._text(kind, reply, items)
        cited: list[EvidenceItem] = []
        if kind is ChatOutcome.ANSWERED:
            cited, problems = self._cited(reply.citations, items)
            problems += self._wrong_with(answer, cited, items)
        else:
            problems = self._wrong_without_sources(kind, answer, items)
        if problems:
            return None, problems
        checked = CheckedAnswer(
            kind,
            readable(answer + self._general(kind, reply)),
            _distinct(source for item in cited for source in item.sources),
            _distinct(source for item in cited for source in item.plan_sources),
            _cited_plans(cited),
        )
        return checked, []

    def _questioned(
        self, checked: CheckedAnswer, items: Sequence[EvidenceItem], asked: AskedPlans
    ) -> list[str]:
        """Why the model should look again, although nothing it wrote is wrong."""
        if checked.outcome is ChatOutcome.ANSWERED and _should_list(checked.plan_ids, asked):
            return self._left_out(checked.answer or "", asked.ids)
        if checked.outcome is ChatOutcome.NOT_IN_PLANS:
            others = [LOOK_AT_OTHERS] if asked.one_is_enough and asked.ids else []
            return [*_overlooked(items), *others]
        return []

    def _reply(self, prompt: PromptName, variables: Mapping[str, str]) -> _Reply:
        output = self._ai().generate_json(prompt, variables)
        return validated_output(_Reply, output, "answer")

    def _text(self, kind: ChatOutcome, reply: _Reply, items: Sequence[EvidenceItem]) -> str:
        """The answer as it may be shown, if it passes the checks."""
        answer = _without_refs(reply.text(), items)
        if kind is ChatOutcome.URGENT:
            leave_out = self._plans.urgent_leave_out
            return _only_sentences(answer, lambda s: not contains_phrase(s, leave_out))
        if kind is ChatOutcome.EXPLAINED:  # an example such as "10%" is made up
            return _only_sentences(answer, self._has_no_facts)
        return answer

    def _general(self, kind: ChatOutcome, reply: _Reply) -> str:
        """The general explanation as a paragraph below the answer; empty if there is none."""
        if kind not in KINDS_WITH_GENERAL or not reply.general:
            return ""
        never = (*self._plans.never_say, *self._plans.never_promise)
        general = reply.general.strip()
        text = _only_sentences(
            general, lambda s: self._has_no_facts(s) and not self._said(s, never)
        )
        # Without its first sentence, the rest is not marked as general and may make no sense.
        starts_the_same = bool(text) and general.startswith(_SENTENCE_END.split(text)[0])
        return f"\n\n{text}" if starts_the_same else ""

    def _has_no_facts(self, sentence: str) -> bool:
        """No number and no plan: a general explanation has no source for them. "Confirm it with
        Example Insurer" only says whom to ask."""
        said = words_before(sentence, self._plans.ask_words)
        return not (numbers_in(sentence) or self._plans.mentioned(said))

    # ------------------------------------------------------------ checks, worded for the model

    def _cited(
        self, citations: Iterable[_Citation], items: Sequence[EvidenceItem]
    ) -> tuple[list[EvidenceItem], list[str]]:
        by_ref = {item.ref: item for item in items}
        cited: list[EvidenceItem] = []
        problems: list[str] = []
        for citation in citations:
            item = by_ref.get(citation.ref.strip(REF_BRACKETS).upper())
            if item is None:
                problems.append(f"There is no item {citation.ref}.")
            elif item.clause is not None and not quote_in_text(
                citation.quote or "", item.clause, self._threshold
            ):
                problems.append(f"The quote for {item.ref} is not copied exactly from that clause.")
            else:
                cited.append(item)
        if not cited and not problems:
            problems.append(
                "The answer cited no item. If an item supports it, cite it. If the items do not "
                "answer the question, choose the kind for what you did not find. If it is about "
                'insurance in general, choose "EXPLAINED".'
            )
        return cited, problems

    def _wrong_with(
        self, answer: str, cited: Sequence[EvidenceItem], items: Sequence[EvidenceItem]
    ) -> list[str]:
        subjects = {item.plan_id for item in cited}  # None: the claim, or the plan list
        allowed = [item for item in items if not subjects or item.plan_id in subjects]
        problems = _wrong_in_text(answer, (item.text for item in allowed))
        plan_ids = _cited_plans(cited)
        if plan_ids:
            problems += self._said(answer, self._plans.never_say)
        if len(subjects) > 1:
            unnamed = set(plan_ids) - set(self._plans.mentioned(answer))
            problems.extend(
                f"Say which facts belong to {self._plans.full_name(plan_id)}."
                for plan_id in plan_ids
                if plan_id in unnamed
            )
        return problems

    def _left_out(self, answer: str, plan_ids: Iterable[str]) -> list[str]:
        named = set(self._plans.mentioned(answer))
        missing = [self._plans.full_name(i) for i in plan_ids if i not in named]
        if not missing:
            return []
        return [
            f"The list leaves out {', '.join(missing)}. Give the whole list again with these too, "
            "also if it is not covered or was not found there."
        ]

    def _said(self, answer: str, never: Iterable[str]) -> list[str]:
        judgement = contains_phrase(without_phrases(answer, self._plans.never_say_except), never)
        if judgement is None:
            return []
        return [f'Do not say "{judgement}": you do not judge or promise.']

    def _wrong_without_sources(
        self, kind: ChatOutcome, answer: str, items: Sequence[EvidenceItem]
    ) -> list[str]:
        problems = self._said(answer, (*self._plans.never_say, *self._plans.never_promise))
        if kind is ChatOutcome.URGENT:
            numbers = [urgent.number for urgent in self._plans.urgent_help]
            if not any(number in answer for number in numbers):
                problems.append("Give the number to call, from URGENT_HELP.")
            return problems + _wrong_in_text(answer, numbers)
        if kind is ChatOutcome.EXPLAINED:
            if not answer:  # every sentence was cut
                return [
                    "A general explanation has no numbers and names no plan or insurer. For a fact "
                    "about a plan, choose ANSWERED and cite it."
                ]
            return problems + _wrong_in_text(answer, ())
        return problems + _wrong_in_text(answer, (item.text for item in items))


def _without_refs(text: str, items: Iterable[EvidenceItem]) -> str:
    """The sources are shown below an answer, so "[PLAN1-F2]" in its text only disturbs. The number
    in it would also look like one that is not in the evidence."""
    refs = "|".join(re.escape(item.ref) for item in items)
    return re.sub(rf"\s*[\[(](?:{refs})(?:,\s*(?:{refs}))*[\])]", "", text) if refs else text


def _overlooked(items: Iterable[EvidenceItem]) -> list[str]:
    """Asks the model to look again: in a long passage it easily misses a word."""
    return [
        f"{item.ref} has these words of the question: {', '.join(item.question_words)}. Read there "
        "what it says about them. If that answers the question or a part of it, choose ANSWERED."
        for item in items
        if item.question_words
    ]


def _only_sentences(text: str, wanted: Callable[[str], bool]) -> str:
    return " ".join(filter(wanted, _SENTENCE_END.split(text))).strip()


def _wrong_in_text(answer: str, allowed: Iterable[str]) -> list[str]:
    if not answer:
        return ["The answer was empty."]
    unknown = new_numbers(_plain_amounts(answer), (_plain_amounts(text) for text in allowed))
    if not unknown:
        return []
    return [
        "Leave out these numbers, they are not in the items you may use: "
        f"{', '.join(sorted(unknown))}."
    ]


def _correction(problems: Sequence[str], kind: ChatOutcome | None, attempt: int) -> str:
    """What the model is told about its reply. Before the last one, also to state no more facts."""
    last_is_next = attempt == ANSWER_ATTEMPTS - 1 and kind in {None, ChatOutcome.ANSWERED}
    return " ".join((*problems, LAST_REPLY) if last_is_next else problems)


def _should_list(cited: Sequence[str], asked: AskedPlans) -> bool:
    """Whether to ask for the plans left out: the answer is a list, or it is only about the plan
    already discussed although the question was about others."""
    if asked.one_is_enough:
        return not set(cited) & set(asked.ids)
    return len(cited) >= SHORTEST_LIST


def _cited_plans(cited: Iterable[EvidenceItem]) -> tuple[str, ...]:
    return _distinct(item.plan_id for item in cited if item.plan_id is not None)


def _distinct(values: Iterable[ItemT]) -> tuple[ItemT, ...]:
    return tuple(dict.fromkeys(values))


def _plain_amounts(text: str) -> str:
    return _ZERO_PAISE.sub("", text)
