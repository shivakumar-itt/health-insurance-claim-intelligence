"""Reading, refreshing, approving and showing plans, with an invented insurer."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.core.errors import (
    ConfigurationError,
    ExternalServiceError,
    InvalidInputError,
    InvalidModelOutputError,
    NotFoundError,
)
from app.domain.plans import PlanVersionStatus, PriceRow, PriceTable
from app.plan_admin import run
from app.services.plan_evidence import price_text
from app.services.plan_reader import PlanDetailReader, pages_about
from app.services.plan_refresh import RefreshOutcome
from tests.unit.services.plan_fakes import (
    CHART_URL,
    OTHER_PLAN,
    PLAN,
    SHEET,
    SHEET_URL,
    UIN,
    PlanHarness,
    item,
    plan_settings,
)

DRAFT, APPROVED = PlanVersionStatus.DRAFT, PlanVersionStatus.APPROVED


@pytest.fixture
def harness() -> PlanHarness:
    return PlanHarness()


# ---------------------------------------------------------------- reading details


def test_keeps_only_details_proved_by_the_document(harness: PlanHarness) -> None:
    group = harness.settings.groups[1]
    facts = harness.reader().read("Example Care", group, "sheet", SHEET)
    assert [(fact.code, fact.value, fact.page) for fact in facts] == [
        ("EXISTING_WAIT", "24 months", 3),  # the unfilled "INR <>" bonus is refused
        ("EXCLUSIONS", "cosmetic surgery", 4),  # once, not twice
        ("EXCLUSIONS", "self-inflicted injury", 4),  # and at most two
    ]


@pytest.mark.parametrize(
    "wrong",
    [
        item("EXISTING_WAIT", "36 months", "Waiting period of 36 months", 3),  # invented number
        item("EXISTING_WAIT", "12 months", "Waiting period of 24 months", 3),  # not in its quote
        item("UNKNOWN", "24 months", page=3),
        {"detail": "EXISTING_WAIT", "value": None, "page": None, "quote": None},
    ],
)
def test_drops_details_without_proof(harness: PlanHarness, wrong: dict[str, object]) -> None:
    harness.ai.items = {"EXISTING_WAIT": [wrong]}
    assert harness.reader().read("Plan", harness.settings.groups[1], "sheet", SHEET) == []


def test_a_miscounted_page_is_corrected(harness: PlanHarness) -> None:
    harness.ai.items = {"EXISTING_WAIT": [item("EXISTING_WAIT", "24 months", page=1)]}
    facts = harness.reader().read("Plan", harness.settings.groups[1], "sheet", SHEET)
    assert [fact.page for fact in facts] == [3]


@pytest.mark.parametrize(
    ("last_line", "kept"),
    [("Maximum Adult: Lifelong", 1), ("Maximum Adult: 65 years", 0), ("Other page: Lifelong", 0)],
)
def test_a_quote_of_separate_lines_needs_every_line(
    harness: PlanHarness, last_line: str, kept: int
) -> None:
    page = "Sum insured.\nMinimum Adult: 18 years\nChild: 90 days\nMaximum Adult: Lifelong"
    quote = f"Minimum Adult: 18 years\n{last_line}"
    harness.ai.items = {"COVER": [item("FAMILY", "18 years", quote, 2)]}
    pages = ("Example", page, "sum insured. Other page: Lifelong")
    assert len(harness.reader().read("Plan", harness.settings.groups[0], "sheet", pages)) == kept


def test_unusable_model_output_is_an_error(harness: PlanHarness) -> None:
    harness.ai.generate_json = lambda *_: {"answer": 1}  # type: ignore[method-assign]
    with pytest.raises(InvalidModelOutputError):
        harness.reader().read("Plan", harness.settings.groups[0], "sheet", SHEET)


def test_sends_the_first_page_and_the_pages_that_matter() -> None:
    pages = ["cover page", "nothing", "bonus", "bonus bonus", "x" * 500 + " bonus bonus bonus"]
    assert list(pages_about(["bonus"], pages, max_chars=100)) == [1, 3, 4]


def test_the_page_a_detail_needs_is_sent_before_the_others() -> None:
    pages = ["cover page", "bonus " * 3, "Childbirth is not covered.", "bonus"]
    assert list(pages_about(["bonus"], pages, max_chars=75)) == [1, 2, 4]
    needed = [(), ("childbirth",), ("not in the document",)]
    assert list(pages_about(["bonus"], pages, max_chars=75, needed=needed)) == [1, 3, 4]


@pytest.mark.parametrize(
    ("quote", "value"),
    [
        ("Maternity Expenses (Code-Excl18)", "Not covered: Maternity Expenses"),
        ("Maternity Expenses (Code-Excl18) 36 months waiting period", "Maternity Expenses"),
    ],
)
def test_a_bare_heading_of_an_exclusion_says_not_covered(
    harness: PlanHarness, quote: str, value: str
) -> None:
    """Unless it is excluded only until a waiting period ends."""
    group = harness.settings.groups[1]
    details = tuple(
        replace(
            d,
            say_first_if_quoted={"excl 18": "Not covered: "},
            say_first_unless_quoted=("waiting period",),
        )
        for d in group.details
    )
    harness.ai.items = {"EXISTING_WAIT": [item("BONUS", "Maternity Expenses", quote, 2)]}
    pages = ("Example", f"Exclusions: {quote}")
    (fact,) = harness.reader().read("Plan", replace(group, details=details), "sheet", pages)
    assert (fact.value, fact.quote) == (value, quote)


@pytest.mark.parametrize("value", ["Bonus", "r. Bonus", "BONUS:"])
def test_a_value_that_only_repeats_the_name_of_the_detail_says_nothing(
    harness: PlanHarness, value: str
) -> None:
    """The line may come from the list of what is covered, or of what is not."""
    harness.ai.items = {"EXISTING_WAIT": [item("BONUS", value, value, 2)]}
    pages = ("Example", f"Exclusions:\nq. Obesity\n{value}\ns. Sterility")
    assert harness.reader().read("Plan", harness.settings.groups[1], "sheet", pages) == []


# ---------------------------------------------------------------- refresh


def test_cover_amounts_come_from_the_prices_if_not_written_elsewhere(harness: PlanHarness) -> None:
    harness.ai.items = {}
    harness.refresh().refresh(PLAN)
    content = harness.refresh().draft(PLAN).draft.content
    (fact,) = content.facts
    assert (fact.code, fact.document, fact.page) == ("COVER", "chart", 1)
    assert fact.value == "\u20b95,00,000, \u20b910,00,000, \u20b925,00,000"
    assert "Cover" not in content.problems[-1]


def test_lost_letters_are_put_back_before_reading(harness: PlanHarness) -> None:
    harness.site.files[SHEET_URL] = tuple(page.replace("floater", "\ufffdoater") for page in SHEET)
    harness.refresh().refresh(PLAN)
    facts = harness.refresh().draft(PLAN).draft.content.facts
    assert "an individual or as a family floater" in [fact.value for fact in facts]


def test_refresh_saves_a_draft_that_visitors_do_not_see(harness: PlanHarness) -> None:
    assert harness.refresh().refresh(PLAN) is RefreshOutcome.DRAFT_SAVED
    draft = harness.store.get(PLAN, DRAFT)
    assert draft is not None
    assert draft.content.uins == (UIN,)
    assert [d.page_count for d in draft.content.documents] == [4, 1]
    assert draft.content.price_tables[0].amount(30, 1_000_000) == 2_000
    assert draft.content.problems == ("Not found: Bonus.",)
    assert len(harness.saved.files) == 2
    assert harness.catalogue().list_plans().plans == ()


def test_unchanged_documents_only_update_the_check_date(harness: PlanHarness) -> None:
    harness.publish()
    calls = len(harness.ai.calls)
    harness.later()
    assert harness.refresh().refresh(PLAN) is RefreshOutcome.UNCHANGED
    assert len(harness.ai.calls) == calls
    approved = harness.store.get(PLAN, APPROVED)
    assert approved is not None
    assert approved.checked_at == harness.now
    assert harness.store.get(PLAN, DRAFT) is None


def test_new_reading_instructions_make_a_new_draft(harness: PlanHarness) -> None:
    harness.publish()
    harness.settings = plan_settings(version="2")
    assert harness.refresh().refresh(PLAN) is RefreshOutcome.DRAFT_SAVED


def test_changed_document_is_reported_and_waits(harness: PlanHarness) -> None:
    harness.publish()
    longer = tuple(page.replace("24 months", "36 months") for page in SHEET)
    harness.site.files[SHEET_URL] = longer
    wait = item("EXISTING_WAIT", "36 months", "Waiting period of 36 months", 3)
    harness.ai.items = {**harness.ai.items, "EXISTING_WAIT": [wait]}
    harness.refresh().refresh(PLAN)
    assert harness.refresh().draft(PLAN).changes == ("EXISTING_WAIT", "EXCLUSIONS")
    waiting = harness.catalogue().list_plans().plans[0].waiting
    assert waiting is not None
    assert waiting.value == "24 months"  # still the approved one


def test_a_changed_price_layout_leaves_prices_out(harness: PlanHarness) -> None:
    harness.site.files[CHART_URL] = ("Premium chart\nAge 5L 10L\n0-40 1000 2000 3000",)
    harness.refresh().refresh(PLAN)
    content = harness.refresh().draft(PLAN).draft.content
    assert content.price_tables == ()
    assert "Prices for All India were left out" in content.problems[0]


@pytest.mark.parametrize(
    ("gst_included", "text"),
    [
        (True, "GST is included"),
        (False, "GST is not included"),
        (None, "The document does not say whether GST is included"),
    ],
)
def test_the_chatbot_is_told_what_the_document_says_about_gst(
    gst_included: bool | None, text: str
) -> None:
    rows = (PriceRow(0, None, (1_000,)),)
    table = PriceTable("India", "One person", gst_included, "chart", 1, (500_000,), rows)
    assert f". {text}. " in price_text(table, [30])


def test_nothing_is_stored_when_a_step_fails(harness: PlanHarness) -> None:
    harness.publish()
    before = dict(harness.store.versions)
    harness.settings = plan_settings(version="2")
    harness.ai.fail_on = "EXISTING_WAIT"  # after the first group was read
    with pytest.raises(ExternalServiceError):
        harness.refresh().refresh(PLAN)
    del harness.site.files[SHEET_URL]
    with pytest.raises(ExternalServiceError):
        harness.refresh().refresh(PLAN)
    assert harness.store.versions == before
    assert len(harness.catalogue().list_plans().plans) == 1


# ---------------------------------------------------------------- approval


def test_approval_needs_a_draft_and_the_still_sold_confirmation(harness: PlanHarness) -> None:
    service = harness.refresh()
    with pytest.raises(NotFoundError, match="no draft"):
        service.approve(PLAN, still_sold=True)
    with pytest.raises(NotFoundError, match="plan settings"):
        service.refresh("unknown")
    service.refresh(PLAN)
    with pytest.raises(InvalidInputError, match="still sells"):
        service.approve(PLAN, still_sold=False)
    assert harness.store.get(PLAN, APPROVED) is None


def test_the_earlier_version_can_be_restored(harness: PlanHarness) -> None:
    harness.publish()
    with pytest.raises(NotFoundError, match="no earlier version"):
        harness.refresh().restore(PLAN)
    first = harness.store.get(PLAN, APPROVED)
    harness.later()
    harness.settings = plan_settings(version="2")
    harness.publish()
    harness.later()
    harness.refresh().restore(PLAN)
    restored = harness.store.get(PLAN, APPROVED)
    assert first is not None
    assert restored is not None
    assert restored.id == first.id


# ---------------------------------------------------------------- what visitors see


def test_card_shows_what_the_documents_say(harness: PlanHarness) -> None:
    harness.publish()
    harness.publish(OTHER_PLAN)
    another, example = harness.catalogue().list_plans().plans  # by insurer name
    assert example.covers == (500_000, 1_000_000, 2_500_000)
    assert example.families == ("INDIVIDUAL", "FAMILY")
    assert [h.value for h in example.highlights] == ["cosmetic surgery"]
    assert example.price is not None
    assert (example.price.amount, example.price.cover, example.price.age) == (2_000, 1_000_000, 30)
    assert not example.outdated
    # The other plan's document says almost nothing, so its card claims nothing.
    assert (another.covers, another.families, another.waiting) == ((), (), None)
    assert another.price is None


def test_plan_not_checked_for_long_is_marked(harness: PlanHarness) -> None:
    harness.publish()
    harness.later(days=31)
    assert harness.catalogue().list_plans().plans[0].outdated


def test_page_lists_missing_details_too(harness: PlanHarness) -> None:
    harness.publish()
    page = harness.catalogue().get_plan(PLAN)
    details = {d.label: [f.value for f in d.facts] for g in page.groups for d in g.details}
    assert details["Bonus"] == []
    assert details["Exclusions"] == ["cosmetic surgery", "self-inflicted injury"]


def test_only_approved_plans_in_the_settings_are_found(harness: PlanHarness) -> None:
    harness.refresh().refresh(PLAN)
    for plan_id in (PLAN, "unknown"):
        with pytest.raises(NotFoundError, match="Plan not found"):
            harness.catalogue().get_plan(plan_id)


# ---------------------------------------------------------------- the command


def _command(harness: PlanHarness, *arguments: str) -> tuple[int, str]:
    lines: list[str] = []
    return run(harness.refresh(), arguments, lines.append), "\n".join(lines)


def test_command_refreshes_reviews_approves_and_restores(harness: PlanHarness) -> None:
    del harness.site.files[CHART_URL]  # one plan fails, the other still goes on
    code, text = _command(harness, "refresh")
    assert code == 1
    assert f"{PLAN}: FAILED. insurer.example answered with status 404" in text
    assert f"{OTHER_PLAN}: DRAFT_SAVED" in text
    code, text = _command(harness, "review")
    assert code == 0
    assert "has no draft" in text
    assert UIN in text
    assert _command(harness, "approve", OTHER_PLAN)[0] == 1
    assert _command(harness, "approve", OTHER_PLAN, "--still-sold")[0] == 0
    assert _command(harness, "restore", OTHER_PLAN)[0] == 1


def test_review_shows_the_insurers_sentence(harness: PlanHarness) -> None:
    harness.refresh().refresh(PLAN)
    text = _command(harness, "review", PLAN)[1]
    assert "- COVER (sheet, page 2): 5 / 10 Lakhs" in text
    assert 'The insurer writes: "Sum insured options: 5 / 10 Lakhs."' in text


def test_command_stops_when_every_plan_would_fail(harness: PlanHarness) -> None:
    def not_set_up() -> PlanDetailReader:
        msg = "OPENROUTER_API_KEY is not set"
        raise ConfigurationError(msg)

    harness.reader = not_set_up  # type: ignore[method-assign]
    code, text = _command(harness, "refresh")
    assert code == 1
    assert "Stopped" in text
    assert OTHER_PLAN not in text


# ---------------------------------------------------------------- search index


def test_documents_are_searchable_once_approved_and_dropped_when_replaced(
    harness: PlanHarness,
) -> None:
    service = harness.refresh()
    service.refresh(PLAN)
    assert harness.vectors.points == {}
    service.approve(PLAN, still_sold=True)
    (first,) = harness.vectors.points  # the price chart is read by code, not searched
    assert first.startswith(f"plan-{PLAN}-")

    harness.site.files[SHEET_URL] = (*SHEET, "New page.")
    harness.later()
    service.refresh(PLAN)
    assert set(harness.vectors.points) == {first}
    service.approve(PLAN, still_sold=True)
    (second,) = harness.vectors.points
    assert second != first
    service.restore(PLAN)
    assert set(harness.vectors.points) == {first}


def test_an_unchanged_refresh_repairs_a_missing_index(harness: PlanHarness) -> None:
    harness.publish()
    harness.vectors.points.clear()  # e.g. another search model was chosen
    assert harness.refresh().refresh(PLAN) is RefreshOutcome.UNCHANGED
    assert len(harness.vectors.points) == 1


def test_a_plan_is_not_shown_if_its_documents_cannot_be_indexed(harness: PlanHarness) -> None:
    service = harness.refresh()
    service.refresh(PLAN)
    harness.saved.files.clear()
    with pytest.raises(NotFoundError):
        service.approve(PLAN, still_sold=True)
    assert harness.store.get(PLAN, APPROVED) is None


def test_a_waiting_period_is_not_an_exclusion() -> None:
    harness = PlanHarness()
    group = next(g for g in harness.settings.groups if g.details[0].code == "EXISTING_WAIT")
    details = tuple(
        replace(d, refuse_if_quoted=("until the expiry",)) if d.code == "EXCLUSIONS" else d
        for d in group.details
    )
    groups = [replace(group, details=details) if g is group else g for g in harness.settings.groups]
    harness.settings = replace(harness.settings, groups=tuple(groups))
    for_now = "Cataract is excluded until the expiry of 24 months."
    always = "Cosmetic surgery is excluded."
    harness.site.files[SHEET_URL] = ("Example", f"Waiting period. {for_now} {always}")
    harness.ai.items = {
        "EXISTING_WAIT": [
            item("EXCLUSIONS", "Cataract", for_now),
            item("EXCLUSIONS", "Cosmetic surgery", always),
        ]
    }
    harness.refresh().refresh(PLAN)
    facts = harness.refresh().draft(PLAN).draft.content.facts
    assert [fact.value for fact in facts if fact.document == "sheet"] == ["Cosmetic surgery"]


@pytest.mark.parametrize(
    ("value", "kept"),
    [
        ("18 years; Lifelong", "18 years; Lifelong"),  # pieces of the quote
        ("18 years up to Lifelong", "Minimum 18 years. Maximum: Lifelong"),  # put together
        ("21 years; Lifelong", None),  # another number
    ],
)
def test_values_in_pieces(value: str, kept: str | None) -> None:
    harness = PlanHarness()
    page = "Minimum 18 years. Maximum: Lifelong"
    harness.site.files[SHEET_URL] = ("Example", f"Sum insured. {page}")
    harness.ai.items = {"COVER": [item("FAMILY", value, page)]}
    harness.refresh().refresh(PLAN)
    facts = harness.refresh().draft(PLAN).draft.content.facts
    assert [fact.value for fact in facts if fact.document == "sheet"] == (
        [] if kept is None else [kept]
    )
