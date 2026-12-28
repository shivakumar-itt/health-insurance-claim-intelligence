"""Questions about a finished analysis: what the model is given, and which answers are shown."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal

import pytest

from app.core.errors import (
    ConflictError,
    ExternalServiceError,
    InvalidInputError,
    InvalidModelOutputError,
    NotFoundError,
)
from app.domain.entities import Case, ChatMessage
from app.domain.enums import CaseStage, ChatOutcome, DocumentType, PromptName, SourceKind
from app.domain.plan_needs import PlanNeeds
from app.services.chat_answering import ANSWER_ATTEMPTS
from app.services.postclaim_service import PostClaimDetails
from app.services.preclaim_service import PreClaimDetails
from tests.unit.services.harness import CHAT_LIMITS, SPECIFIC_ILLNESS_CLAUSE, Harness

Reply = Mapping[str, object]


def _reply(answer: str | None, *citations: tuple[str, str | None], kind: str = "ANSWERED") -> Reply:
    return {
        "kind": kind,
        "answer": answer,
        "citations": [{"ref": ref, "quote": quote} for ref, quote in citations],
    }


@pytest.fixture
def harness() -> Harness:
    return Harness()


@pytest.fixture
def case(harness: Harness) -> Case:
    details = PreClaimDetails(
        treatment="Cataract surgery",
        planned_date=date(2024, 6, 15),
        estimated_cost=Decimal(100000),
        pre_existing_condition=False,
    )
    return harness.preclaim().analyse(None, harness.uploads(harness.policy()), details)


def _ask(harness: Harness, case: Case, reply: Reply, question: str = "Why?") -> ChatMessage:
    harness.ai.chat = lambda _: reply
    return harness.chat().ask(case.id, question)


def _sent(harness: Harness) -> dict[str, str]:
    prompt, variables = harness.ai.calls[-1]
    assert prompt is PromptName.ANSWER_QUESTION
    return variables


def _citing_clause(answer: str, clause: str, quote: str | None) -> Callable[..., Reply]:
    """A model that cites ``clause`` by the label it has in the prompt it was given."""

    def reply(variables: Mapping[str, str]) -> Reply:
        before = variables["policy_clauses"].split(clause)[0]
        return _reply(answer, (re.findall(r"\[(P\d+)\]", before)[-1], quote))

    return reply


# ---------------------------------------------------------------- what the model is given


def test_model_gets_report_form_details_clauses_and_question(harness: Harness, case: Case) -> None:
    _ask(
        harness, case, _reply("Happy to help.", kind="SMALL_TALK"), "  Is there a waiting period?  "
    )
    sent = _sent(harness)
    assert sent["question"] == "Is there a waiting period?"
    assert sent["conversation"] == "(none)"
    for expected in ("[RESULT]", "[F1]", "[CHECKLIST]", "[GUIDANCE]", "[LIMITS]"):
        assert expected in sent["case_data"]
    assert "Cataract surgery" in sent["case_data"]
    assert "100000" in sent["case_data"]
    assert SPECIFIC_ILLNESS_CLAUSE in sent["policy_clauses"]


def test_clauses_come_from_this_cases_policy_only(harness: Harness, case: Case) -> None:
    other = harness.parser.register(b"%PDF-other", "Initial waiting period: 99 days. Other policy.")
    other_id = harness.indexing().ingest(other, "other.pdf").policy_id
    assert other_id != case.policy_id
    harness.store.searches.clear()
    _ask(harness, case, _reply("Happy to help.", kind="SMALL_TALK"), "Initial waiting period?")
    assert set(harness.store.searches) == {case.policy_id}
    assert "99 days" not in _sent(harness)["policy_clauses"]


def test_follow_up_gets_the_latest_messages(harness: Harness, case: Case) -> None:
    for number in range(CHAT_LIMITS.context_messages + 1):
        _ask(harness, case, _reply("It is settled.", ("F1", None)), f"Question {'abc'[number]}?")
    _ask(harness, case, _reply("A lawyer can tell you.", kind="ADVICE"), "Should I sue?")
    _ask(harness, case, _reply("Happy to help.", kind="SMALL_TALK"), "Thanks")
    conversation = _sent(harness)["conversation"]
    assert conversation == (
        "User: Question c?\nAssistant: It is settled.\n\nUser: Should I sue?\nAssistant: "
        "A lawyer can tell you."
    )


# ---------------------------------------------------------------- answers that are shown


def test_answer_is_stored_with_the_sources_of_its_citations(harness: Harness, case: Case) -> None:
    message = _ask(harness, case, _reply(" The check is settled. ", ("[f1]", None), ("F1", None)))
    assert (message.outcome, message.answer) == (ChatOutcome.ANSWERED, "The check is settled.")
    assert message.sources
    assert len(set(message.sources)) == len(message.sources)
    assert harness.chat().history(case.id) == [message]


@pytest.mark.parametrize(
    ("quote", "outcome"),
    [
        ("24 months of continuous cover", ChatOutcome.ANSWERED),
        ("12 months of continuous cover", ChatOutcome.NOT_CONFIRMED),
        ("Policy [Page 2", ChatOutcome.NOT_CONFIRMED),  # our label, not the policy's words
        ("", ChatOutcome.NOT_CONFIRMED),
        (None, ChatOutcome.NOT_CONFIRMED),
    ],
)
def test_policy_citation_needs_a_quote_from_that_clause(
    harness: Harness, case: Case, quote: str | None, outcome: ChatOutcome
) -> None:
    answer = "Your policy asks for 24 months."
    harness.ai.chat = _citing_clause(answer, SPECIFIC_ILLNESS_CLAUSE, quote)
    message = harness.chat().ask(case.id, "Waiting period for cataract surgery?")
    assert message.outcome is outcome
    if outcome is ChatOutcome.ANSWERED:
        assert message.answer == answer
        assert [(s.kind, s.page) for s in message.sources] == [(SourceKind.POLICY, 2)]
    else:
        assert (message.answer, message.sources) == (None, ())


def test_amounts_match_whatever_their_format(harness: Harness, case: Case) -> None:
    for text, shown in (
        ("You entered 1,00,000.", "You entered 1,00,000."),
        ("You entered 100,000.00 rupees.", "You entered ₹1,00,000."),
    ):
        assert _ask(harness, case, _reply(text, ("RESULT", None))).answer == shown


# ---------------------------------------------------------------- answers that are not shown


@pytest.mark.parametrize(
    "reply",
    [
        _reply("You have a 90% chance.", ("RESULT", None)),
        _reply("It is settled."),
        _reply("It is settled.", ("F1", None), ("F77", None)),
        _reply("  ", ("F1", None)),
        _reply(None, ("F1", None)),
    ],
    ids=["new number", "no citation", "unknown citation", "blank", "missing"],
)
def test_unsupported_answers_are_not_shown(harness: Harness, case: Case, reply: Reply) -> None:
    message = _ask(harness, case, reply)
    assert message.outcome is ChatOutcome.NOT_CONFIRMED
    assert message.answer is None
    assert message.sources == ()


def test_a_failed_answer_is_corrected_once_under_the_same_checks(
    harness: Harness, case: Case
) -> None:
    replies = [
        _reply("It is not 77 months.", ("F1", None), ("F99", None)),
        _reply("That does not match. The check is settled.", ("F1", None)),
    ]
    corrections: list[str] = []

    def chat(variables: Mapping[str, str]) -> Reply:
        corrections.append(variables["correction"])
        return replies[len(corrections) - 1]

    harness.ai.chat = chat
    message = harness.chat().ask(case.id, "Is the waiting period 77 months?")
    assert message.answer == "That does not match. The check is settled."
    assert corrections[0] == "(none)"
    assert "F99" in corrections[1]
    assert "77" in corrections[1]


def test_corrections_are_limited(harness: Harness, case: Case) -> None:
    before = len(harness.ai.calls)
    message = _ask(harness, case, _reply("It is 77 months.", ("F1", None)))
    assert message.outcome is ChatOutcome.NOT_CONFIRMED
    assert len(harness.ai.calls) - before == ANSWER_ATTEMPTS


def test_a_number_from_the_question_is_not_evidence(harness: Harness, case: Case) -> None:
    reply = _reply("Yes, it is 77 months.", ("F1", None))
    message = _ask(harness, case, reply, "Is the waiting period 77 months?")
    assert message.outcome is ChatOutcome.NOT_CONFIRMED


@pytest.mark.parametrize("kind", ["NOT_IN_CASE", "NEW_ANALYSIS_NEEDED", "ADVICE", "SMALL_TALK"])
def test_replies_without_a_source_are_worded_by_the_model(
    harness: Harness, case: Case, kind: str
) -> None:
    message = _ask(harness, case, _reply("Glad to help.", kind=kind))
    assert (message.outcome.value, message.answer) == (kind, "Glad to help.")


@pytest.mark.parametrize(
    "text", ["It will be approved.", "It is the best.", "It is 77 months.", None]
)
def test_replies_without_a_source_may_not_promise_judge_or_invent(
    harness: Harness, case: Case, text: str | None
) -> None:
    message = _ask(harness, case, _reply(text, kind="ADVICE"))
    assert (message.outcome, message.answer) == (ChatOutcome.NOT_CONFIRMED, None)


# ---------------------------------------------------------------- limits and failures


def test_asking_never_changes_the_case(harness: Harness, case: Case) -> None:
    before = harness.repository.get(case.id)
    _ask(harness, case, _reply("It is settled.", ("F1", None)))
    assert harness.repository.get(case.id) == before


def test_history_is_bounded_and_per_case(harness: Harness, case: Case) -> None:
    other = harness.preclaim().analyse(
        None, harness.uploads(harness.policy()), PreClaimDetails(treatment="Hernia repair")
    )
    for letter in "abcd":
        _ask(harness, case, _reply("Happy to help.", kind="SMALL_TALK"), letter)
    history = harness.chat().history(case.id)
    assert [message.question for message in history] == ["b", "c", "d"]
    assert harness.chat().history(other.id) == []


def test_invalid_questions_and_cases(harness: Harness, case: Case) -> None:
    chat = harness.chat()
    for question in ("", "   ", "x" * (CHAT_LIMITS.question_max_chars + 1)):
        with pytest.raises(InvalidInputError):
            chat.ask(case.id, question)
    with pytest.raises(NotFoundError):
        chat.ask(uuid.uuid4(), "Why?")
    with pytest.raises(NotFoundError):
        chat.history(uuid.uuid4())
    unfinished = harness.cases().create(CaseStage.PRE_CLAIM)
    with pytest.raises(ConflictError):
        chat.ask(unfinished.id, "Why?")


def test_model_failures_store_nothing(harness: Harness, case: Case) -> None:
    for bad in ({"answer": "x"}, {"kind": "ANSWERED", "citations": "F1"}):
        with pytest.raises(InvalidModelOutputError):
            _ask(harness, case, bad)

    def unavailable(_: Mapping[str, str]) -> Reply:
        msg = "down"
        raise ExternalServiceError(msg)

    harness.ai.chat = unavailable
    with pytest.raises(ExternalServiceError):
        harness.chat().ask(case.id, "Why?")
    assert harness.chat().history(case.id) == []


STATEMENT = "The claim is rejected because hair transplant procedures are an exclusion"
EXCLUSION_CLAUSE = "Exclusions: we will not pay for Hair transplant procedures."


@pytest.fixture
def rejected_case(harness: Harness) -> Case:
    harness.ai.letter = {
        "insurer_reason": STATEMENT,
        "statements": [{"text": STATEMENT, "page": 1, "basis": "EXCLUSION"}],
    }
    letter = harness.document(DocumentType.REJECTION_LETTER, f"{STATEMENT}.")
    uploads = harness.uploads(harness.policy(), letter)
    return harness.postclaim().analyse(None, uploads, PostClaimDetails())


def test_letter_statements_can_be_cited(harness: Harness, rejected_case: Case) -> None:
    reply = _reply("The insurer relied on an exclusion.", ("L1", None))
    message = _ask(harness, rejected_case, reply)
    assert message.outcome is ChatOutcome.ANSWERED
    assert DocumentType.REJECTION_LETTER in {source.document_type for source in message.sources}
    assert STATEMENT in _sent(harness)["case_data"]


def test_a_question_without_a_topic_finds_the_clause_the_insurer_relied_on(
    harness: Harness, rejected_case: Case
) -> None:
    question = "Is that correct?"
    assert rejected_case.treatment is None
    assert rejected_case.policy_id is not None
    alone = harness.retrieval().search(rejected_case.policy_id, question)
    assert EXCLUSION_CLAUSE not in [chunk.text for chunk in alone]

    _ask(harness, rejected_case, _reply("Happy to help.", kind="SMALL_TALK"), question)
    assert EXCLUSION_CLAUSE in _sent(harness)["policy_clauses"]


# ---------------------------------------------------------------- plans on a claim's page


def test_plans_are_sent_only_when_the_question_concerns_them(harness: Harness, case: Case) -> None:
    harness.plans.publish()
    small_talk = _reply("Happy to help.", kind="SMALL_TALK")
    _ask(harness, case, small_talk, "What does my policy say about waiting?")
    assert _sent(harness)["plans"] == "(none)"
    for question in ("What does Example Care say?", "Are there plans without a wait?"):
        _ask(harness, case, small_talk, question)
        assert "] Example Care (Example Insurer). Existing wait" in _sent(harness)["plans"]
        assert "Example Care" not in _sent(harness)["case_data"]


def test_a_plans_number_cannot_support_a_statement_about_the_claim(
    harness: Harness, case: Case
) -> None:
    harness.plans.publish()
    price = "₹2,000"  # of Example Care, for the example age
    question = "What does Example Care cost?"
    wrong = _ask(harness, case, _reply(f"Your policy costs {price}.", ("RESULT", None)), question)
    assert price in _sent(harness)["plans"]
    assert wrong.outcome is ChatOutcome.NOT_CONFIRMED
    reply = _reply(f"Example Care costs {price} a year.", ("PLAN1-PRICE1", None))
    right = _ask(harness, case, reply, question)
    assert right.outcome is ChatOutcome.ANSWERED
    assert (right.sources, [s.plan for s in right.plan_sources]) == ((), ["Example Care"])


def test_mixing_claim_and_plan_must_name_the_plan(harness: Harness, case: Case) -> None:
    harness.plans.publish()
    for answer, outcome in (
        ("They differ.", ChatOutcome.NOT_CONFIRMED),
        ("Your policy differs from Example Care.", ChatOutcome.ANSWERED),
    ):
        reply = _reply(answer, ("RESULT", None), ("PLAN1-PRICE1", None))
        message = _ask(harness, case, reply, "How does Example Care compare with my policy?")
        assert message.outcome is outcome


def test_suggestions_on_a_claims_page_use_only_what_is_typed(harness: Harness, case: Case) -> None:
    harness.plans.publish()
    harness.ai.needs = lambda _: {"kind": "NEEDS"}
    message = harness.chat().ask(case.id, "Which plan should I take?")
    assert message.outcome is ChatOutcome.ASK_NEEDS
    assert message.advice is not None
    assert message.advice.needs == PlanNeeds()
    prompt, variables = harness.ai.calls[-1]
    assert prompt is PromptName.READ_PLAN_NEEDS
    assert variables["message"] == "Which plan should I take?"
    assert (variables["known"], variables["asked"]) == ("(none)", "(none)")


def test_nothing_is_suggested_while_no_plan_is_published(harness: Harness, case: Case) -> None:
    reply = _reply(None, kind="PLAN_CHOICE")
    message = _ask(harness, case, reply, "Which plan should I take?")
    assert (message.outcome, message.advice) == (ChatOutcome.NO_PLANS, None)


def test_a_greeting_on_a_claims_page_goes_to_the_model(harness: Harness, case: Case) -> None:
    message = _ask(
        harness, case, _reply("Hello! Ask me about this result.", kind="SMALL_TALK"), "Hi"
    )
    assert message.answer == "Hello! Ask me about this result."
    assert _sent(harness)["question"] == "Hi"
