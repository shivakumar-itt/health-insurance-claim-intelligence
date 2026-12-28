"""The plan settings files load, and a broken file stops the app with a clear message."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.infrastructure.config.yaml_plan_config import (
    CATALOGUE_FILE,
    CHAT_FILE,
    SOURCES_FILE,
    SUGGESTIONS_FILE,
    YamlPlanConfigLoader,
)
from app.services.plan_reader import pages_about


@pytest.fixture
def folder(settings: Settings, tmp_path: Path) -> Path:
    for name in (SOURCES_FILE, CATALOGUE_FILE, CHAT_FILE, SUGGESTIONS_FILE):
        shutil.copy(settings.plans_config_dir / name, tmp_path / name)
    return tmp_path


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text("utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), "utf-8")


def test_real_files_load(folder: Path) -> None:
    loaded = YamlPlanConfigLoader(folder).load()
    assert loaded.plans
    assert all(plan.id == key for key, plan in loaded.plans.items())
    assert all(word == word.lower() for group in loaded.groups for word in group.search_words)


def test_a_price_table_may_say_that_gst_is_not_stated(folder: Path) -> None:
    _replace(folder / SOURCES_FILE, "gst_included: false", "gst_included: null")
    _replace(folder / SOURCES_FILE, "table_on_page: 1", "columns: [4, 11]")
    plans = YamlPlanConfigLoader(folder).load().plans.values()
    tables = [table for plan in plans for table in plan.price_tables]
    assert any(table.gst_included is None for table in tables)
    assert any(table.columns == (4, 11) for table in tables)


@pytest.mark.parametrize("wording", ["Co-payment", "Copayment", "Co-pay", "Co Pay"])
def test_the_page_with_the_co_payment_is_sent_to_the_ai(folder: Path, wording: str) -> None:
    groups = YamlPlanConfigLoader(folder).load().groups
    group = next(g for g in groups if any(d.code == "CO_PAYMENT" for d in g.details))
    pages = ["Cover", "Other text", f"{wording}: 5 % on all admissible claim amount."]
    assert 3 in pages_about(group.search_words, pages, max_chars=1000)


@pytest.mark.parametrize(
    ("code", "text"),
    [
        ("MATERNITY", "Medical expenses traceable to childbirth (Code-Excl18)"),
        ("EXCLUSIONS", "Cosmetic or plastic surgery: Code- Excl 08"),
        ("ROOM_RENT", "Room Rent up to 2% of the sum insured"),
    ],
)
def test_the_page_a_detail_needs_is_always_sent(folder: Path, code: str, text: str) -> None:
    groups = YamlPlanConfigLoader(folder).load().groups
    detail = next(d for g in groups for d in g.details if d.code == code)
    pages = ["Cover", "sum insured, exclusion, not payable. " * 5, text]
    chosen = pages_about(["sum insured"], pages, 100, [detail.page_words])
    assert list(chosen) == [1, 3]


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        (SOURCES_FILE, "url: https://cms.", "url: http://cms.", "https link to an allowed host"),
        (SOURCES_FILE, "url: https://cms.", "url: https://other.", "allowed host"),
        (SOURCES_FILE, "id: niva-bupa-reassure-2", "id: niva-bupa-reassure", "used twice"),
        (SOURCES_FILE, "- document: price-chart", "- document: missing", "unknown names: missing"),
        (SOURCES_FILE, "read_details: true", "read_details: false", "no document with"),
        (SOURCES_FILE, "plans:", "plnas:", "invalid plan settings"),
        (SOURCES_FILE, "table_on_page: 1", "table_on_page: 0", "invalid plan settings"),
        (SOURCES_FILE, "table_on_page: 1", "columns: [4, 3]", "columns"),
        (SOURCES_FILE, "table_on_page: 1", "columns: [0, 3]", "columns"),
        (
            SOURCES_FILE,
            "table_on_page: 1",
            "table_on_page: 1\n        text_down_columns: true",
            "cannot go with",
        ),
        (SOURCES_FILE, "gst_included: false", "gst_known: false", "invalid plan settings"),
        (CATALOGUE_FILE, "waiting: PRE_EXISTING_WAIT", "waiting: OTHER", "unknown names: OTHER"),
        (CATALOGUE_FILE, "'_{3,}'", "'('", "invalid plan settings"),
        (CATALOGUE_FILE, "[childbirth,", "[Childbirth,", "invalid plan settings"),
        (CATALOGUE_FILE, "groups:", "groups: [", "not valid YAML"),
        (CHAT_FILE, "  care-supreme:", "  other-plan:", "unknown names: other-plan"),
        (CHAT_FILE, "  care-supreme: [Care Supreme]\n", "", "no names for: care-supreme"),
        (CHAT_FILE, "  Star Health: [", "  Star: [", "unknown names: Star"),
        (CHAT_FILE, "  MATERNITY:", "  BIRTH:", "unknown names: BIRTH"),
        (CHAT_FILE, "plans_per_question: 3", "plans_per_question: 0", "invalid plan settings"),
        (SUGGESTIONS_FILE, "ADULT: ADULT_ENTRY_AGE", "ADULT: OTHER", "unknown names: OTHER"),
        (SUGGESTIONS_FILE, "detail: MATERNITY", "detail: BIRTH", "unknown names: BIRTH"),
        (SUGGESTIONS_FILE, "family_type: FAMILY", "family_type: GROUP", "unknown names: GROUP"),
        (SUGGESTIONS_FILE, "  new-india-floater-mediclaim:", "  other-plan:", "other-plan"),
        (SUGGESTIONS_FILE, "up_to_months: 12,", "up_to_months: 60,", "shortest wait"),
        (SUGGESTIONS_FILE, "code: NO_CO_PAYMENT", "code: MATERNITY", "used twice"),
        (SUGGESTIONS_FILE, "asks: [PEOPLE]", "asks: [NAME]", "invalid plan settings"),
        (SUGGESTIONS_FILE, "{2: 5, 3: 10, 4: 15}", "{1: 5}", "invalid plan settings"),
    ],
)
def test_broken_files_are_refused(
    folder: Path, file: str, old: str, new: str, message: str
) -> None:
    _replace(folder / file, old, new)
    with pytest.raises(ConfigurationError, match=message):
        YamlPlanConfigLoader(folder).load()


def test_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot be read"):
        YamlPlanConfigLoader(tmp_path).load()
