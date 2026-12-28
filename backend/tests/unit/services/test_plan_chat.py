"""Questions about plans: which plans are used, what the model gets, and which answers are shown."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import replace

import pytest

from app.core.errors import ExternalServiceError, InvalidInputError
from app.domain.entities import ChatMessage
from app.domain.enums import ChatOutcome, PromptName
from tests.unit.services.plan_fakes import (
    CHART_URL,
    KEEP_DAYS,
    OTHER_PLAN,
    OTHER_URL,
    PLAN,
    SHEET_URL,
    PlanHarness,
)

CHAT = uuid.UUID(int=1)
CLAUSE = "Waiting period of 24 months for pre-existing diseases."
Reply = Mapping[str, object]


def _reply(answer: str | None, *citations: tuple[str, str | None], kind: str = "ANSWERED") -> Reply:
    return {
        "kind": kind,
        "answer": answer,
        "citations": [{"ref": ref, "quote": quote} for ref, quote in citations],
    }


SMALL_TALK = _reply("Happy to help.", kind="SMALL_TALK")


@pytest.fixture
def harness() -> PlanHarness:
    """Both plans approved. Sorted by insurer: PLAN1 is Another Plan, PLAN2 is Example Care."""
    harness = PlanHarness()
    harness.site.files[OTHER_URL] = ("Another Plan.", "Waiting period of 48 months.")
    harness.publish(PLAN)
    harness.ai.items = {
        "EXISTING_WAIT": [
            {
                "detail": "EXISTING_WAIT",
                "value": "48 months",
                "page": 2,
                "quote": "Waiting period of 48 months.",
            }
        ]
    }
    harness.publish(OTHER_PLAN)
    return harness


def _ask(
    harness: PlanHarness, reply: Reply, question: str = "Tell me more", plan: str | None = None
) -> ChatMessage:
    harness.chat_ai.chat = lambda _: reply
    return harness.chat().ask(CHAT, question, plan)


def _answer_in_turn(harness: PlanHarness, *replies: Reply | Exception) -> None:
    left = iter(replies)

    def reply(_: Mapping[str, str]) -> Reply:
        following = next(left)
        if isinstance(following, Exception):
            raise following
        return following

    harness.chat_ai.chat = reply


def _sent(harness: PlanHarness) -> str:
    prompt, variables = harness.chat_ai.calls[-1]
    assert prompt is PromptName.ANSWER_PLAN_QUESTION
    return variables["plans"]


def _ref(harness: PlanHarness, text: str) -> str:
    """The reference of the item in the last prompt that has ``text``."""
    return next(i for i in _sent(harness).split("\n\n[") if text in i).split("]")[0].strip("[")


# ---------------------------------------------------------------- which plans are used


@pytest.mark.parametrize(
    ("question", "open_plan", "about"),
    [
        ("Waiting period of Example Care?", None, (PLAN,)),
        ("Waiting period?", PLAN, (PLAN,)),
        ("And for Another Plan?", PLAN, (OTHER_PLAN,)),
        ("What are waiting periods?", None, ()),
        ("Waiting period?", "unknown-plan", ()),
    ],
)
def test_plan_in_question_is_the_named_one_then_the_open_one(
    harness: PlanHarness, question: str, open_plan: str | None, about: tuple[str, ...]
) -> None:
    assert _ask(harness, SMALL_TALK, question, open_plan).plan_ids == about


def test_a_follow_up_is_about_the_plan_before(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Tell me about Example Care")
    harness.vectors.searches.clear()
    assert _ask(harness, SMALL_TALK, "How long is the wait?").plan_ids == (PLAN,)
    assert harness.vectors.searches
    assert all(PLAN in index_id for index_id in harness.vectors.searches)


def test_comparing_uses_the_open_plan_too(harness: PlanHarness) -> None:
    harness.vectors.searches.clear()
    _ask(harness, SMALL_TALK, "Compare it with Another Plan", PLAN)
    searched = " ".join(harness.vectors.searches)
    assert PLAN in searched
    assert OTHER_PLAN in searched


def test_a_named_plan_replaces_the_one_before(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How long is the wait of Another Plan?")
    _ask(harness, SMALL_TALK, "And of Example Care?")
    assert "48 months" not in _sent(harness)


def test_a_follow_up_about_several_plans_leaves_none_out(harness: PlanHarness) -> None:
    chat = replace(harness.settings.chat, plans_per_question=1)
    harness.settings = replace(harness.settings, chat=chat)
    _ask(harness, SMALL_TALK, "Compare Example Care with Another Plan")
    _ask(harness, SMALL_TALK, "How long is their wait?")
    assert "24 months" in _sent(harness)
    assert "48 months" in _sent(harness)
    _ask(harness, SMALL_TALK, "Thanks")
    assert "[PLAN" not in _sent(harness)


def test_only_approved_plans_are_used(harness: PlanHarness) -> None:
    harness.store.versions = {
        key: version for key, version in harness.store.versions.items() if version.plan_id == PLAN
    }
    assert _ask(harness, SMALL_TALK, "Is Another Plan good?").plan_ids == ()
    assert "48 months" not in _sent(harness)


def test_without_plans_the_model_is_not_asked() -> None:
    harness = PlanHarness()
    message = harness.chat().ask(CHAT, "Which plans do you have?")
    assert message.outcome is ChatOutcome.NO_PLANS
    assert harness.chat_ai.calls == []
    assert harness.chat().history(CHAT) == [message]


@pytest.mark.parametrize("text", ["hi", "how many insurence you are offering?", "Which plans?"])
def test_every_message_is_answered_by_the_model(harness: PlanHarness, text: str) -> None:
    message = _ask(harness, SMALL_TALK, text)
    assert message.answer == "Happy to help."
    assert len(harness.chat_ai.calls) == 1


def test_the_model_can_say_how_many_plans_there_are(harness: PlanHarness) -> None:
    reply = _reply("There are 2 plans: Example Care and Another Plan.", ("LIST", None))
    message = _ask(harness, reply, "How many plans do you have?")
    assert (message.outcome, message.plan_sources) == (ChatOutcome.ANSWERED, ())
    assert (
        "[LIST] Plans on this website: 2. Insurers: 2. "
        "Another Insurer: Another Plan; Example Insurer: Example Care"
    ) in _sent(harness)
    wrong = _ask(harness, _reply("There are 7 plans.", ("LIST", None)), "How many?")
    assert wrong.outcome is ChatOutcome.NOT_CONFIRMED


# ---------------------------------------------------------------- what the model gets


def test_model_gets_facts_passages_and_prices_of_the_plan(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Tell me about Example Care")
    sent = _sent(harness)
    assert "Example Care (Example Insurer). Existing wait: 24 months" in sent
    assert "Information sheet [Page 2" in sent
    assert "Not found when the insurer's documents were read: Bonus." in sent
    assert "Age 30:" in sent


def test_price_question_gets_every_cover_amount_and_no_other_details(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How much is Example Care at 45?")
    sent = _sent(harness)
    assert "Age 45: 5 lakh (5,00,000) cover ₹3,000; 10 lakh (10,00,000) cover ₹4,000" in sent
    assert "Existing wait: 24 months" not in sent
    _ask(harness, SMALL_TALK, "How much is Another Plan?")
    assert "Another Plan (Another Insurer). The insurer's documents have no price table" in _sent(
        harness
    )


def test_prices_use_the_age_before_or_the_example_age(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Price of Example Care?")
    assert "Age 30:" in _sent(harness)
    _ask(harness, SMALL_TALK, "And if I am 50?")
    _ask(harness, SMALL_TALK, "With 25 lakh cover?")
    assert "Age 50:" in _sent(harness)
    assert "Age 30:" not in _sent(harness)


def test_general_questions_get_only_the_details_they_ask_for(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Hello")
    assert "[LIST]" in _sent(harness)
    assert "[PLAN" not in _sent(harness)
    _ask(harness, SMALL_TALK, "What is excluded?")
    assert "Exclusions: cosmetic surgery" in _sent(harness)
    for left_out in ("Existing wait: 24", "-PRICE", "-D1]"):
        assert left_out not in _sent(harness)


def test_a_spelling_mistake_still_finds_the_detail(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Which exclussions are there?")
    assert "Exclusions: cosmetic surgery" in _sent(harness)


def test_prices_of_all_plans_are_for_one_cover_amount(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "What is the price at 45 for 5 lakh cover?")
    sent = _sent(harness)
    assert "Age 45: 5 lakh (5,00,000) cover ₹3,000. Prices for other cover amounts" in sent
    assert "₹4,000" not in sent


def test_a_named_plan_gets_every_price_only_if_prices_are_asked_for(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Is Example Care for me? I am 45")
    assert _sent(harness).count("cover ₹") == 1
    _ask(harness, SMALL_TALK, "What is the price of Example Care at 45?")
    assert _sent(harness).count("cover ₹") > 1


def test_other_plans_are_sent_only_for_a_question_about_plans_in_general(
    harness: PlanHarness,
) -> None:
    _ask(harness, SMALL_TALK, "How long is the wait of Example Care?")
    assert "48 months" not in _sent(harness)
    _ask(harness, SMALL_TALK, "Do other plans wait longer than Example Care?")
    assert "48 months" in _sent(harness)


def test_asking_for_other_plans_looks_beyond_the_open_one(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How long is the wait?", PLAN)
    assert "48 months" not in _sent(harness)
    for _ in range(2):  # asked again, it still means the wait
        _ask(harness, SMALL_TALK, "any other health insurance with this kind of info??", PLAN)
        assert "Existing wait: 24 months" in _sent(harness)
        assert "Existing wait: 48 months" in _sent(harness)
        assert "Exclusions: cosmetic surgery" not in _sent(harness)


def test_a_new_detail_of_other_plans_replaces_the_one_before(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How long is the wait?", PLAN)
    _ask(harness, SMALL_TALK, "What do others say is excluded?", PLAN)
    assert "Exclusions: cosmetic surgery" in _sent(harness)
    assert "Existing wait:" not in _sent(harness)


def test_the_model_knows_which_plan_is_open(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How long is the wait in this plan?", PLAN)
    assert 'the page of Example Care (Example Insurer) open: "this plan"' in _sent(harness)
    _ask(harness, SMALL_TALK, "How long is the wait?")
    assert "open:" not in _sent(harness)


def test_other_plans_without_a_detail_get_those_of_the_cards(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "What about others?", PLAN)
    assert "Existing wait: 24 months" in _sent(harness)
    assert "Existing wait: 48 months" in _sent(harness)
    assert "-PRICE" not in _sent(harness)


def test_an_answer_about_other_plans_is_not_only_about_the_open_one(harness: PlanHarness) -> None:
    _answer_in_turn(
        harness,
        _reply("Example Care: 24 months.", ("PLAN2-F3", None)),
        _reply("Another Plan: 48 months.", ("PLAN1-F1", None)),
    )
    message = harness.chat().ask(CHAT, "Do others have a wait?", PLAN)
    assert message.plan_ids == (OTHER_PLAN,)


def test_other_plans_not_answered_do_not_link_to_the_open_one(harness: PlanHarness) -> None:
    reply = _reply("I did not find that.", kind="NOT_IN_PLANS")
    assert _ask(harness, reply, "Any others?", PLAN).plan_sources == ()


def test_not_found_is_questioned_if_other_plans_have_the_detail(harness: PlanHarness) -> None:
    _answer_in_turn(
        harness,
        _reply("I did not find that.", kind="NOT_IN_PLANS"),
        _reply("Another Plan: 48 months.", ("PLAN1-F1", None)),
    )
    message = harness.chat().ask(CHAT, "Do others have a wait?", PLAN)
    assert message.plan_ids == (OTHER_PLAN,)


def test_comparing_a_detail_leaves_out_the_other_details(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Compare the wait of Example Care with Another Plan")
    assert "Existing wait: 24" in _sent(harness)
    assert "Exclusions: cosmetic surgery" not in _sent(harness)
    _ask(harness, SMALL_TALK, "Compare Example Care with Another Plan")
    assert "Exclusions: cosmetic surgery" in _sent(harness)


def test_a_price_question_does_not_narrow_the_next_question(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How much is Example Care?")
    _ask(harness, SMALL_TALK, "Tell me about Example Care")
    assert "Existing wait: 24 months" in _sent(harness)


def test_other_topics_are_searched_in_every_plan(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Which plans are a family floter?")
    sent = _sent(harness)
    assert "Example Care (Example Insurer). Information sheet [Page 2]\n" in sent
    assert "as a family floater." in sent
    assert "[GAPS] Not found" in sent
    assert "floater: Another Plan (Another Insurer)." in sent
    reply = _reply("Example Care is sold as a family floater.", ("PLAN2-T1", None))
    message = _ask(harness, reply, "Which plans are a family floater?")
    assert [source.page for source in message.plan_sources] == [2]


def test_plans_without_the_detail_asked_for_are_named(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "hello")
    assert "[GAPS]" not in _sent(harness)
    _ask(harness, SMALL_TALK, "What is excluded?")
    assert "Exclusions: Another Plan (Another Insurer)." in _sent(harness)


@pytest.mark.parametrize(
    ("kind", "answer", "outcome"),
    [
        ("EXPLAINED", "A co-payment is your share of each claim.", ChatOutcome.EXPLAINED),
        ("EXPLAINED", "You pay 10% of each claim.", ChatOutcome.NOT_CONFIRMED),
        ("EXPLAINED", "Example Care asks for a share.", ChatOutcome.NOT_CONFIRMED),
        ("URGENT", "Please call 999 now.", ChatOutcome.URGENT),
        ("URGENT", "Please go to a hospital now.", ChatOutcome.NOT_CONFIRMED),
        ("URGENT", "Please call 999 or 911 now.", ChatOutcome.NOT_CONFIRMED),
        ("UNSAFE", "I cannot help with that.", ChatOutcome.UNSAFE),
        ("OFF_TOPIC", "I can only help with health insurance.", ChatOutcome.OFF_TOPIC),
        ("UNCLEAR", "Do you mean the waiting period?", ChatOutcome.UNCLEAR),
        ("SOMETHING_ELSE", "Hello.", ChatOutcome.NOT_CONFIRMED),
        (" small_talk ", "Hello.", ChatOutcome.SMALL_TALK),
    ],
)
def test_replies_without_sources_are_checked_by_kind(
    harness: PlanHarness, kind: str, answer: str, outcome: ChatOutcome
) -> None:
    message = _ask(harness, _reply(answer, kind=kind))
    assert message.outcome is outcome
    assert message.answer == (None if outcome is ChatOutcome.NOT_CONFIRMED else answer)


@pytest.mark.parametrize("fact", ["For example, you pay 10%.", "Example Care has one too."])
def test_facts_without_a_source_are_cut_from_an_explanation(
    harness: PlanHarness, fact: str
) -> None:
    answer = f"A co-payment is your share. {fact} The insurer pays the rest."
    message = _ask(harness, _reply(answer, kind="EXPLAINED"))
    assert message.answer == "A co-payment is your share. The insurer pays the rest."


def test_a_list_that_leaves_out_plans_is_questioned(
    harness: PlanHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("app.services.chat_answering.SHORTEST_LIST", 1)
    question = "How long do people wait?"
    _ask(harness, SMALL_TALK, question)
    reply = _reply("Example Care: 24 months", (_ref(harness, "24 months"), None))
    message = _ask(harness, reply, question)
    assert "leaves out Another Plan (Another Insurer)." in (
        harness.chat_ai.calls[-1][1]["correction"]
    )
    assert message.outcome is ChatOutcome.ANSWERED  # the second time it is accepted
    asked = len(harness.chat_ai.calls)
    _ask(harness, reply, "How long is the wait of Example Care?")
    assert len(harness.chat_ai.calls) == asked + 1


@pytest.mark.parametrize(
    "second",
    [
        _reply("I did not find that.", kind="NOT_IN_PLANS"),
        _reply("Another Plan: 99 months.", ("PLAN1-F1", None)),
        {"kind": "ANSWERED", "answer": ["not a text"]},
        ExternalServiceError("Too many requests"),
    ],
)
def test_an_incomplete_list_is_shown_if_nothing_better_comes(
    harness: PlanHarness, monkeypatch: pytest.MonkeyPatch, second: Reply | Exception
) -> None:
    monkeypatch.setattr("app.services.chat_answering.SHORTEST_LIST", 1)
    question = "How long do people wait?"
    _ask(harness, SMALL_TALK, question)
    first = _reply("Example Care: 24 months", (_ref(harness, "24 months"), None))
    _answer_in_turn(harness, first, second)
    message = harness.chat().ask(CHAT, question)
    assert (message.outcome, message.answer) == (ChatOutcome.ANSWERED, "Example Care: 24 months")


def test_a_reply_in_the_wrong_form_is_corrected(harness: PlanHarness) -> None:
    _answer_in_turn(harness, {"kind": "SMALL_TALK", "answer": ["not a text"]}, SMALL_TALK)
    assert harness.chat().ask(CHAT, "hello").outcome is ChatOutcome.SMALL_TALK
    assert "JSON shape" in harness.chat_ai.calls[-1][1]["correction"]


def test_a_list_is_shown_below_the_answer(harness: PlanHarness) -> None:
    lines = ["Example Care: sold here", "- Another Plan: sold here", " "]
    reply = {**_reply("We have these plans:", ("LIST", None)), "lines": lines}
    message = _ask(harness, reply, "Which plans?")
    assert message.answer == (
        "We have these plans:\n- Example Care: sold here\n- Another Plan: sold here"
    )


def test_a_list_of_objects_is_read_as_lines(harness: PlanHarness) -> None:
    """Small models write {"plan": ..., "info": ...} instead of one text for each line."""
    lines = [
        {"plan": "Example Care", "info": "sold here"},
        {"plan": "Another Plan", "info": None},
        '{"ref": "LIST", "quote": null}',
    ]
    message = _ask(harness, {**_reply("Both plans:", ("LIST", None)), "lines": lines})
    assert message.answer == "Both plans:\n- Example Care: sold here\n- Another Plan"


def test_references_are_not_shown_in_the_answer(harness: PlanHarness) -> None:
    reply = _reply(
        "Two plans [LIST]: Example Care (LIST) and [other] Another Plan.", ("LIST", None)
    )
    message = _ask(harness, reply, "How many plans?")
    assert message.answer == "Two plans: Example Care and [other] Another Plan."


def test_an_urgent_reply_says_nothing_about_plans(harness: PlanHarness) -> None:
    answer = "Please call 999 now! The plan will cover the hospital. Stay with him."
    message = _ask(harness, _reply(answer, kind="URGENT"))
    assert message.answer == "Please call 999 now! Stay with him."


def test_the_model_gets_the_numbers_to_call(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "hello")
    assert harness.chat_ai.calls[-1][1]["urgent_help"] == "Any emergency: 999"


def test_not_found_is_questioned_if_a_passage_has_the_words(harness: PlanHarness) -> None:
    not_found = _reply("I did not find that.", kind="NOT_IN_PLANS")
    message = _ask(harness, not_found, "Is cosmetic surgery excluded in Example Care?")
    assert "has these words of the question: cosmetic, surgery." in (
        harness.chat_ai.calls[-1][1]["correction"]
    )
    assert message.outcome is ChatOutcome.NOT_IN_PLANS  # the second time it is accepted
    asked = len(harness.chat_ai.calls)
    _ask(harness, not_found, "Does Example Care pay for yoga?")
    assert len(harness.chat_ai.calls) == asked + 1


def test_the_first_not_found_is_shown_if_nothing_better_comes(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Are diseases covered?", PLAN)
    first = _reply("The document does not list the diseases.", kind="NOT_IN_PLANS")
    _answer_in_turn(harness, first, _reply("All of them, after 99 months.", ("PLAN2-F1", None)))
    message = harness.chat().ask(CHAT, "Which diseases are meant?", PLAN)
    assert message.outcome is ChatOutcome.NOT_IN_PLANS
    assert message.answer == "The document does not list the diseases."
    assert "words of the question" in harness.chat_ai.calls[-1][1]["correction"]


def test_plans_in_one_question_share_the_passages(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Example Care")
    alone = _sent(harness).count("-D")
    _ask(harness, SMALL_TALK, "Compare Example Care with Another Plan")
    assert _sent(harness).count("[PLAN2-D") <= max(1, alone)
    assert _sent(harness).count("-D") <= 4


# ---------------------------------------------------------------- answers


def test_answer_keeps_its_plan_and_page(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Example Care?")
    ref = _ref(harness, "Existing wait: 24")
    message = _ask(harness, _reply("Example Care: 24 months.", (ref, None)), "How long?")
    assert (message.outcome, message.answer) == (
        ChatOutcome.ANSWERED,
        "Example Care: 24 months.",
    )
    (source,) = message.plan_sources
    assert (source.plan, source.document, source.url, source.page) == (
        "Example Care",
        "Information sheet",
        SHEET_URL,
        3,
    )
    assert message.case_id is None
    assert harness.chat().history(CHAT)[-1] == message


@pytest.mark.parametrize(
    ("quote", "outcome"),
    [
        (CLAUSE, ChatOutcome.ANSWERED),
        ("Waiting period of 36 months", ChatOutcome.NOT_CONFIRMED),
        (None, ChatOutcome.NOT_CONFIRMED),
    ],
)
def test_a_passage_needs_an_exact_quote(
    harness: PlanHarness, quote: str | None, outcome: ChatOutcome
) -> None:
    question = "Waiting period for pre-existing diseases in Example Care?"
    _ask(harness, SMALL_TALK, question)
    ref = _ref(harness, CLAUSE)
    assert "-D" in ref
    message = _ask(harness, _reply("It is 24 months.", (ref, quote)), question)
    assert message.outcome is outcome


def test_a_number_of_another_plan_is_not_accepted(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "How long do the plans and Example Care wait?")
    ref = _ref(harness, "Existing wait: 24")
    assert "48 months" in _sent(harness)
    message = _ask(harness, _reply("Example Care: 48 months.", (ref, None)), "How long?")
    assert (message.outcome, message.answer) == (ChatOutcome.NOT_CONFIRMED, None)


def test_a_comparison_must_name_each_plan(harness: PlanHarness) -> None:
    question = "Compare Example Care and Another Plan"
    _ask(harness, SMALL_TALK, question)
    refs = [(_ref(harness, f"Existing wait: {n}"), None) for n in (24, 48)]
    vague = _ask(harness, _reply("One has 24 months, the other 48.", *refs), question)
    assert vague.outcome is ChatOutcome.NOT_CONFIRMED
    assert "Another Plan (Another Insurer)" in harness.chat_ai.calls[-1][1]["correction"]
    clear = _reply("Example Care has 24 months, Another Plan has 48.", *refs)
    message = _ask(harness, clear, question)
    assert message.outcome is ChatOutcome.ANSWERED
    assert set(message.plan_ids) == {PLAN, OTHER_PLAN}


@pytest.mark.parametrize("words", ["the best plan", "Best for you", "best to buy", "guaranteed"])
def test_judgements_are_not_shown(harness: PlanHarness, words: str) -> None:
    _ask(harness, SMALL_TALK, "Example Care?")
    ref = _ref(harness, "Existing wait: 24")
    message = _ask(harness, _reply(f"Example Care is {words}.", (ref, None)))
    assert message.outcome is ChatOutcome.NOT_CONFIRMED


def test_advice_to_confirm_is_no_judgement(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Example Care?")
    answer = "Example Care has 24 months. It is best to confirm this with the insurer."
    message = _ask(harness, _reply(answer, (_ref(harness, "Existing wait: 24"), None)))
    assert (message.outcome, message.answer) == (ChatOutcome.ANSWERED, answer)


GENERAL = "In general, a child can be added at renewal."


def test_a_general_explanation_follows_what_the_documents_say(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Example Care?")
    ref = _ref(harness, "Existing wait: 24")
    answered = {**_reply("Example Care has 24 months.", (ref, None)), "general": GENERAL}
    assert _ask(harness, answered).answer == f"Example Care has 24 months.\n\n{GENERAL}"
    not_found = {**_reply("I did not find that.", kind="NOT_IN_PLANS"), "general": GENERAL}
    message = _ask(harness, not_found, "Can I add yoga to Example Care?")
    assert message.answer == f"I did not find that.\n\n{GENERAL}"


@pytest.mark.parametrize(
    "sentence",
    [
        "It takes 30 days.",
        "Example Care does so too.",
        "It is the best way.",
        "It will be approved.",
    ],
)
def test_a_general_explanation_has_no_facts_or_promises(
    harness: PlanHarness, sentence: str
) -> None:
    reply = _reply("I did not find that.", kind="NOT_IN_PLANS")
    message = _ask(harness, {**reply, "general": f"{GENERAL} {sentence}"}, "Is yoga covered?")
    assert message.answer == f"I did not find that.\n\n{GENERAL}"
    message = _ask(harness, {**reply, "general": f"{sentence} Ask them."}, "Is yoga covered?")
    assert message.answer == "I did not find that."


def test_a_general_explanation_may_say_whom_to_ask(harness: PlanHarness) -> None:
    general = "In general, this is possible, but please confirm it with Example Insurer."
    reply = {**_reply("I did not find that.", kind="NOT_IN_PLANS"), "general": general}
    assert _ask(harness, reply, "Is yoga covered?").answer == f"I did not find that.\n\n{general}"


def test_other_kinds_have_no_general_explanation(harness: PlanHarness) -> None:
    message = _ask(harness, {**_reply("Please call 999.", kind="URGENT"), "general": GENERAL})
    assert message.answer == "Please call 999."


def test_after_two_unsupported_answers_the_model_says_so_itself(harness: PlanHarness) -> None:
    replies = [
        _reply("Yes."),
        _reply("Yes, it is."),
        _reply("I could not confirm that.", kind="NOT_IN_PLANS"),
    ]
    harness.chat_ai.chat = lambda _: replies.pop(0)
    message = harness.chat().ask(CHAT, "Can I add a child to Example Care?", None)
    assert message.outcome is ChatOutcome.NOT_IN_PLANS
    assert message.answer == "I could not confirm that."
    corrections = [variables["correction"] for _, variables in harness.chat_ai.calls[-3:]]
    assert ["not make this clear" in text for text in corrections] == [False, False, True]


def test_the_last_reply_may_not_be_an_answer(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK, "Example Care?")
    good = _reply("Example Care has 24 months.", (_ref(harness, "Existing wait: 24"), None))
    replies = [_reply("Yes."), _reply("Yes."), good]
    harness.chat_ai.chat = lambda _: replies.pop(0)
    assert harness.chat().ask(CHAT, "Example Care?").outcome is ChatOutcome.NOT_CONFIRMED


def test_when_the_documents_do_not_say_the_answer_links_to_them(harness: PlanHarness) -> None:
    reply = _reply("I did not find that.", kind="NOT_IN_PLANS")
    message = _ask(harness, reply, "Is yoga covered by Example Care?")
    assert message.answer == "I did not find that."
    assert [(s.url, s.page) for s in message.plan_sources] == [(SHEET_URL, None), (CHART_URL, None)]


@pytest.mark.parametrize("kind", ["NEEDS_CLAIM", "ADVICE", "SMALL_TALK"])
def test_replies_without_a_source_are_worded_by_the_model(harness: PlanHarness, kind: str) -> None:
    message = _ask(harness, _reply("Glad to help.", kind=kind))
    assert (message.outcome.value, message.answer) == (kind, "Glad to help.")


@pytest.mark.parametrize(
    "text", ["It will be approved.", "It is the best.", "It is 77 months.", None]
)
def test_replies_without_a_source_may_not_promise_judge_or_invent(
    harness: PlanHarness, text: str | None
) -> None:
    message = _ask(harness, _reply(text, kind="ADVICE"))
    assert (message.outcome, message.answer) == (ChatOutcome.NOT_CONFIRMED, None)


def test_a_kind_of_the_claim_chat_is_corrected(harness: PlanHarness) -> None:
    message = _ask(harness, _reply(None, kind="NOT_IN_CASE"))
    assert message.outcome is ChatOutcome.NOT_CONFIRMED
    assert "NOT_IN_CASE" in harness.chat_ai.calls[-1][1]["correction"]


# ---------------------------------------------------------------- conversations


def test_conversations_are_separate_bounded_and_can_be_cleared(harness: PlanHarness) -> None:
    for letter in "abcd":
        _ask(harness, SMALL_TALK, letter)
    other = uuid.UUID(int=2)
    harness.chat().ask(other, "x")
    assert [m.question for m in harness.chat().history(CHAT)] == ["b", "c", "d"]
    harness.chat().clear(CHAT)
    assert harness.chat().history(CHAT) == []
    assert [m.question for m in harness.chat().history(other)] == ["x"]


def test_unused_conversations_are_hidden_then_deleted(harness: PlanHarness) -> None:
    _ask(harness, SMALL_TALK)
    harness.later(KEEP_DAYS)
    assert harness.chat().history(CHAT)
    harness.later()
    assert harness.chat().history(CHAT) == []
    assert harness.messages.messages
    harness.chat().ask(uuid.UUID(int=2), "x")
    assert [m.question for m in harness.messages.messages] == ["x"]


def test_bad_questions_and_model_failures_store_nothing(harness: PlanHarness) -> None:
    for question in ("", "  ", "x" * 201):
        with pytest.raises(InvalidInputError):
            harness.chat().ask(CHAT, question)

    def unavailable(_: Mapping[str, str]) -> Reply:
        msg = "down"
        raise ExternalServiceError(msg)

    harness.chat_ai.chat = unavailable
    with pytest.raises(ExternalServiceError):
        harness.chat().ask(CHAT, "Why?")
    assert harness.chat().history(CHAT) == []
