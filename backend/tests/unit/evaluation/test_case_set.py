"""The evaluation set file is valid, balanced, and every label is detectable by design."""

from __future__ import annotations

import copy
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.domain.enums import CaseStage, DocumentType
from tests.evaluation.case_set import CASES_FILE, CaseSet, load_case_set
from tests.unit.services.harness import load_config


@pytest.fixture(scope="module")
def raw() -> dict[str, Any]:
    with CASES_FILE.open(encoding="utf-8") as handle:
        data: dict[str, Any] = yaml.safe_load(handle)
    return data


def test_the_set_has_ten_cases_per_stage() -> None:
    case_set = load_case_set()
    stages = [case.stage for case in case_set.cases]
    assert stages.count(CaseStage.PRE_CLAIM) == stages.count(CaseStage.POST_CLAIM) == 10


def test_some_cases_have_planted_errors_and_some_are_blocking() -> None:
    case_set = load_case_set()
    assert sum(len(case.labels.planted_errors) for case in case_set.cases) >= 4
    assert any(c.labels.blocking for c in case_set.cases if c.stage is CaseStage.PRE_CLAIM)


def test_each_planted_error_is_read_from_at_least_two_papers() -> None:
    """A planted field can only be found if two papers carry it (fields per type from config)."""
    fields_by_type = load_config().fields_by_document_type
    for case in load_case_set().cases:
        for name in case.labels.planted_errors:
            carriers = [p for p in case.papers if name in fields_by_type.get(p.type, ())]
            assert len(carriers) >= 2, f"{case.id}: {name} is read from fewer than two papers"


def test_every_case_has_a_retrieval_label_and_known_policy() -> None:
    case_set = load_case_set()
    for case in case_set.cases:
        assert case.policy in case_set.policies
        assert case.labels.retrieval


def test_select_returns_the_named_cases_and_rejects_unknown_ids() -> None:
    case_set = load_case_set()
    assert [c.id for c in case_set.select(["POST-02", "PRE-01"])] == ["PRE-01", "POST-02"]
    assert len(case_set.select(None)) == 20
    with pytest.raises(ValueError, match="unknown case ids"):
        case_set.select(["PRE-99"])


def test_duplicate_case_ids_are_rejected(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    data["cases"][1]["id"] = data["cases"][0]["id"]
    with pytest.raises(ValidationError, match="duplicate case ids"):
        CaseSet.model_validate(data)


def test_a_result_from_the_wrong_stage_is_rejected(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    data["cases"][0]["labels"]["result"] = "APPEARS_JUSTIFIED"
    with pytest.raises(ValidationError, match="does not belong to stage"):
        CaseSet.model_validate(data)


def test_a_post_claim_case_without_a_letter_is_rejected(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    post = next(c for c in data["cases"] if c["stage"] == "POST_CLAIM")
    post["papers"] = [p for p in post["papers"] if p["type"] != DocumentType.REJECTION_LETTER]
    with pytest.raises(ValidationError, match="needs one letter"):
        CaseSet.model_validate(data)


def test_a_retrieval_label_beyond_the_policy_pages_is_rejected(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    data["cases"][0]["labels"]["retrieval"] = [{"topic": "WAITING_PERIODS", "pages": [99]}]
    with pytest.raises(ValidationError, match="page the policy does not have"):
        CaseSet.model_validate(data)


def test_an_unbalanced_set_is_rejected(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    data["cases"] = data["cases"][:-1]
    with pytest.raises(ValidationError, match="cases per stage"):
        CaseSet.model_validate(data)


def test_a_block_needs_exactly_one_kind(raw: dict[str, Any]) -> None:
    data = copy.deepcopy(raw)
    data["policies"]["P1"]["pages"][0][0] = {"h1": "Title", "p": "and text"}
    with pytest.raises(ValidationError, match="exactly one of"):
        CaseSet.model_validate(data)
