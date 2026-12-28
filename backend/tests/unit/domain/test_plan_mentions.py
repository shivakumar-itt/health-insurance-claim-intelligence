"""Plan names in a question, using the names in the real settings file."""

from __future__ import annotations

import pytest

from app.core.settings import Settings
from app.domain.plan_mentions import (
    NameMatching,
    PlanNames,
    asks_about_others,
    contains_phrase,
    excerpt_about,
    mentioned_plans,
)
from app.infrastructure.config.yaml_plan_config import YamlPlanConfigLoader

CARE, OPTIMA = "care-supreme", "hdfc-ergo-optima-secure"
NIA_FLOATER, NIA_AROGYA = "new-india-floater-mediclaim", "new-india-arogya-sanjeevani"
SBI_AROGYA = "sbi-general-arogya-sanjeevani"
REASSURE, REASSURE_2 = "niva-bupa-reassure", "niva-bupa-reassure-2"
GENERALI = "generali-central-health-absolute"
ASSURE, WOMEN = "star-health-assure", "star-women-care"


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Does Care Supreme cover maternity?", (CARE,)),
        ("what is optma secure waiting period", (OPTIMA,)),
        ("Tell me about ReAssure 2.0", (REASSURE_2,)),
        ("tell me about reassure2", (REASSURE_2,)),
        ("Tell me about ReAssure", (REASSURE,)),
        ("Compare ReAssure and ReAssure 2.0", (REASSURE, REASSURE_2)),
        ("Arogya Sanjeevani premium", (NIA_AROGYA, SBI_AROGYA)),
        ("SBI Arogya Sanjeevani premium", (SBI_AROGYA,)),
        ("Arogya Sanjeevani from New India or Care Supreme?", (NIA_AROGYA, CARE)),
        ("New India Floater for my family", (NIA_FLOATER,)),
        ("What does HDFC offer?", (OPTIMA,)),
        ("Which Star Health plans are there?", (ASSURE, WOMEN)),
        ("Compare Star Women Care with HDFC", (WOMEN, OPTIMA)),
        ("Compare Optima Secure with Care Supreme", (OPTIMA, CARE)),
        ("When does my cover start?", ()),
        ("Is my health care covered? I care about price", ()),
        ("Are you sure? Can you reassure 3 of us?", (REASSURE,)),
        ("In general, can I add a child at renewal?", ()),
        ("Generali plan for my family", (GENERALI,)),
        ("What does genrali cover?", (GENERALI,)),
        ("SBI General premium", (SBI_AROGYA,)),
        ("", ()),
    ],
)
def test_mentioned_plans(settings: Settings, question: str, expected: tuple[str, ...]) -> None:
    loaded = YamlPlanConfigLoader(settings.plans_config_dir).load()
    chat = loaded.chat
    names = [
        PlanNames(p.id, p.insurer, chat.plan_names[p.id], chat.insurer_names[p.insurer])
        for p in loaded.plans.values()
    ]
    matching = NameMatching(
        chat.name_match_threshold, chat.exact_below_letters, chat.everyday_words
    )
    assert mentioned_plans(question, names, matching) == expected


def test_contains_phrase_needs_whole_words() -> None:
    assert contains_phrase("Is a Co-Payment due?", ["room", "co payment"]) == "co payment"
    assert contains_phrase("the bestseller", ["best"]) is None


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("day care",), "all Day-Care treatments are"),
        (("care",), "Day-Care treatments are"),
        (("dental", "covered"), "are covered here"),
        (("car",), None),
        (("dental",), None),
    ],
)
def test_excerpt_has_whole_words_around_the_phrase(
    words: tuple[str, ...], expected: str | None
) -> None:
    text = "Under this plan all Day-Care treatments are covered here"
    assert excerpt_about(text, words, before=3, after=12) == expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("we have any other insurence plan that have this kind of info??", True),
        ("any other good health insurance?", True),
        ("which policy covers my parents", True),
        ("is there another company with a shorter wait?", True),
        ("look into others", True),
        ("can you look into other", True),
        ("show me another", True),
        ("which of them cover maternity?", True),
        ("koi aur plan hai?", True),
        ("what does this plan cover?", False),
        ("what other benefits does this plan have?", False),
        ("which illnesses are excluded in this policy?", False),
        ("who family members are included here?", False),
        ("tell me more", False),
    ],
)
def test_questions_about_other_plans(settings: Settings, question: str, expected: bool) -> None:
    chat = YamlPlanConfigLoader(settings.plans_config_dir).load().chat
    matching = NameMatching(chat.name_match_threshold, chat.exact_below_letters)
    assert asks_about_others(question, chat.other_plans, matching) is expected
