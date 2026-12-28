"""Suggesting plans in a conversation: what is asked, what is believed, and when plans are shown."""

from __future__ import annotations

import uuid
from collections.abc import Mapping

import pytest

from app.core.errors import InvalidModelOutputError
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from app.domain.plan_needs import Person, PersonKind, PlanNeeds
from app.domain.plan_suggestions import PlanAdvice, SuggestionRule
from tests.unit.services.plan_fakes import OTHER_PLAN, PLAN, PlanHarness

CHAT = uuid.UUID(int=1)
START = "Which plan should I take?"
ADULT, CHILD = PersonKind.ADULT, PersonKind.CHILD
SELF: Mapping[str, object] = {"people": [{"who": "ADULT", "age": 34}]}


@pytest.fixture
def harness() -> PlanHarness:
    harness = PlanHarness()
    harness.publish(PLAN)
    harness.publish(OTHER_PLAN)
    return harness


def _say(
    harness: PlanHarness, text: str, read: Mapping[str, object] | None = None, kind: str = "NEEDS"
) -> ChatMessage:
    harness.chat_ai.needs = lambda _: {"kind": kind, **(read or {})}
    return harness.chat().ask(CHAT, text)


def _skip_to_plans(harness: PlanHarness) -> ChatMessage:
    while True:
        message = _say(harness, "skip")
        if message.outcome is not ChatOutcome.ASK_NEEDS:
            return message


def _advice(message: ChatMessage) -> PlanAdvice:
    assert message.advice is not None
    return message.advice


def _prompts(harness: PlanHarness) -> list[PromptName]:
    return harness.chat_ai.prompts()


def test_a_whole_conversation(harness: PlanHarness) -> None:
    first = _say(harness, START)
    assert (first.outcome, _advice(first).question) == (ChatOutcome.ASK_NEEDS, "Who is it for?")
    second = _say(harness, "Me 34", SELF)
    assert _advice(second).question == "Cover and budget?"
    third = _say(harness, "10 lakh, 5000 a year", {"cover": "10 lakh", "budget": "5000 a year"})
    assert _advice(third).question == "Any illness?"
    last = _say(harness, "Yes", {"illness": True})
    assert last.outcome is ChatOutcome.SUGGESTED
    assert _advice(last).needs == PlanNeeds((Person(ADULT, 34),), 1_000_000, 5_000, True)
    plans = _advice(last).plans
    assert plans[0].plan_id == PLAN
    assert (plans[0].cover, plans[0].prices[0].amount) == (1_000_000, 2_000)
    assert last.plan_ids == tuple(plan.plan_id for plan in plans)
    assert set(_prompts(harness)) == {PromptName.READ_PLAN_NEEDS}  # nothing else was asked


def test_questions_already_answered_are_not_asked(harness: PlanHarness) -> None:
    message = _say(
        harness,
        "Which plan should I take? I am 34, want 5 lakh for 3000",
        {"cover": "5 lakh", "budget": "3000", **SELF},
    )
    assert _advice(message).question == "Any illness?"


def test_skipping_needs_no_ai_and_is_not_asked_again(harness: PlanHarness) -> None:
    _say(harness, START)
    calls = len(harness.chat_ai.calls)
    skipped = _say(harness, "Skip!")
    assert _advice(skipped).question == "Cover and budget?"
    assert len(harness.chat_ai.calls) == calls


def test_a_partly_answered_question_is_not_repeated(harness: PlanHarness) -> None:
    _say(harness, f"{START} I am 34", SELF)
    assert _advice(_say(harness, "10 lakh", {"cover": "10 lakh"})).question == "Any illness?"


def test_nothing_told_means_no_suggestion(harness: PlanHarness) -> None:
    for text in (START, "skip", "skip"):
        _say(harness, text)
    message = _say(harness, "skip")
    assert (message.outcome, message.advice) == (ChatOutcome.PLAN_CHOICE, None)


def test_a_question_in_between_is_answered_and_the_suggestion_continues(
    harness: PlanHarness,
) -> None:
    _say(harness, f"{START} I am 34", SELF)
    harness.chat_ai.chat = lambda _: {"kind": "SMALL_TALK", "answer": "Sure.", "citations": []}
    between = _say(harness, "What is cover?", kind="OTHER")
    assert (between.outcome, between.advice) == (ChatOutcome.SMALL_TALK, None)
    again = _say(harness, START)
    assert _advice(again).question == "Cover and budget?"
    assert _advice(again).needs.people == (Person(ADULT, 34),)


def test_the_model_can_recognise_other_ways_of_asking(harness: PlanHarness) -> None:
    harness.chat_ai.chat = lambda _: {"kind": "PLAN_CHOICE", "answer": None, "citations": []}
    message = _say(harness, "I am 34, what do you think suits me?", SELF)
    assert _advice(message).question == "Cover and budget?"


def test_a_change_after_the_plans_keeps_the_other_needs(harness: PlanHarness) -> None:
    _say(
        harness,
        f"{START} I am 34, 10 lakh, 5000",
        {"cover": "10 lakh", "budget": "5000", "illness": False, **SELF},
    )
    _skip_to_plans(harness)
    harness.chat_ai.chat = lambda _: {"kind": "PLAN_CHOICE", "answer": None, "citations": []}
    changed = _say(harness, "And for 5 lakh?", {"cover": "5 lakh"})
    assert changed.outcome is ChatOutcome.SUGGESTED
    assert _advice(changed).needs.cover == 500_000
    assert _advice(changed).needs.people == (Person(ADULT, 34),)


@pytest.mark.parametrize(
    ("text", "read", "needs"),
    [
        ("Me", {"people": [{"who": "ADULT", "age": 45}]}, PlanNeeds((Person(ADULT),))),
        (
            "me 34 and our baby of 6 months",
            {"people": [{"who": "ADULT", "age": 34}, {"who": "CHILD", "age": 0}]},
            PlanNeeds((Person(ADULT, 34), Person(CHILD, 0))),
        ),
        ("some cover", {"cover": "10 lakh"}, PlanNeeds()),
        ("10 to 15 lakh", {"cover": "10 to 15 lakh"}, PlanNeeds(cover=1_000_000)),
        ("15-20k", {"budget": "15-20k"}, PlanNeeds(budget=20_000)),
        (
            "1500 a month",
            {"budget": "1500 a month", "budget_per": "MONTH"},
            PlanNeeds(budget=18_000),
        ),
        ("yes", {"preferences": ["MATERNITY", "FREE_GYM"]}, PlanNeeds(preferences=("MATERNITY",))),
    ],
)
def test_only_what_is_in_the_message_is_believed(
    harness: PlanHarness, text: str, read: Mapping[str, object], needs: PlanNeeds
) -> None:
    _say(harness, START)
    assert _advice(_say(harness, text, read)).needs == needs


def test_no_plan_fits_says_why() -> None:
    harness = PlanHarness()
    harness.publish(PLAN)
    _say(harness, f"{START} 9 crore", {"cover": "9 crore"})
    message = _skip_to_plans(harness)
    assert message.outcome is ChatOutcome.NO_PLAN_FITS
    assert _advice(message).ruled_out_by is SuggestionRule.COVER
    assert message.plan_ids == ()


def test_unreadable_output_stores_nothing(harness: PlanHarness) -> None:
    with pytest.raises(InvalidModelOutputError):
        _say(harness, START, kind="SOMETHING")
    assert harness.chat().history(CHAT) == []


def test_without_plans_nothing_is_asked() -> None:
    harness = PlanHarness()
    assert _say(harness, START).outcome is ChatOutcome.NO_PLANS
    assert harness.chat_ai.calls == []


def test_a_follow_up_knows_which_plans_were_shown(harness: PlanHarness) -> None:
    _say(
        harness,
        f"{START} I am 34, 5 lakh, 5000",
        {"cover": "5 lakh", "budget": "5000", "illness": False, **SELF},
    )
    shown = _skip_to_plans(harness)
    harness.chat_ai.chat = lambda _: {"kind": "SMALL_TALK", "answer": "Sure.", "citations": []}
    assert harness.chat().ask(CHAT, "Why the first one?").plan_ids == shown.plan_ids
    assert "Example Care" in harness.chat_ai.calls[-1][1]["conversation"]
