"""Extraction keeps a value only if its quote is on the stated page and contains the value."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

import pytest

from app.core.errors import InvalidModelOutputError
from app.domain.entities import ExtractedField
from app.domain.enums import DocumentType, FieldName, PolicyTermName, PromptName
from app.domain.ports import ParsedChunk
from app.domain.value_objects import Duration
from app.services.field_extraction import (
    POLICY_DEFAULT_SOURCE,
    ExtractionSettings,
    FieldExtractor,
    document_source_factory,
    policy_source,
)

CHUNKS = (
    ParsedChunk("Discharge summary. Patient: Test Person Alpha.", 1, "Header"),
    ParsedChunk("Admitted on 02/01/2025 and discharged on 05/01/2025.", 2, "Stay"),
)
SETTINGS = ExtractionSettings(quote_threshold=90.0, day_first=True, max_chars=10_000)


@dataclass
class CannedAI:
    output: Mapping[str, object]
    variables: list[Mapping[str, str]] = field(default_factory=list)

    def generate_json(
        self, prompt: PromptName, variables: Mapping[str, str]
    ) -> Mapping[str, object]:
        assert prompt is PromptName.EXTRACT_FIELDS
        self.variables.append(variables)
        return self.output

    def generate_text(self, prompt: PromptName, variables: Mapping[str, str]) -> str:
        raise AssertionError


def _item(name: str, value: str | None, page: int | None, quote: str | None) -> dict[str, object]:
    return {"field": name, "value": value, "page": page, "quote": quote}


def _extract(
    *items: dict[str, object], names: tuple[FieldName, ...] = (FieldName.ADMISSION_DATE,)
) -> tuple[ExtractedField, ...]:
    factory, default = document_source_factory(DocumentType.DISCHARGE_SUMMARY, "doc-1")
    extractor = FieldExtractor(CannedAI({"fields": list(items)}), SETTINGS)
    return extractor.extract_fields(DocumentType.DISCHARGE_SUMMARY, names, CHUNKS, factory, default)


def test_value_with_matching_quote_is_parsed_and_sourced() -> None:
    (result,) = _extract(_item("ADMISSION_DATE", "02/01/2025", 2, "Admitted on 02/01/2025"))
    assert result.value == date(2025, 1, 2)
    assert result.source.page == 2
    assert result.source.document_id == "doc-1"


@pytest.mark.parametrize(
    "item",
    [
        _item("ADMISSION_DATE", "02/01/2025", 1, "Admitted on 02/01/2025"),  # wrong page
        _item("ADMISSION_DATE", "03/01/2025", 2, "Admitted on 03/01/2025"),  # quote not in text
        _item("ADMISSION_DATE", "09/09/2025", 2, "Admitted on 02/01/2025"),  # value not in quote
        _item("ADMISSION_DATE", "02/01/2025", 2, None),  # no quote
        _item("ADMISSION_DATE", "soon", 2, "Admitted"),  # unparseable
        _item("ADMISSION_DATE", None, None, None),  # not found
    ],
)
def test_failed_checks_count_as_missing(item: dict[str, object]) -> None:
    (result,) = _extract(item)
    assert result.value is None
    assert result.source.page == 1  # the document, not a claimed location


def test_unrequested_and_duplicate_fields_are_ignored() -> None:
    (result,) = _extract(
        _item("DIAGNOSIS", "Flu", 1, "Patient"),
        _item("ADMISSION_DATE", "02/01/2025", 2, "Admitted on 02/01/2025"),
        _item("ADMISSION_DATE", "05/01/2025", 2, "discharged on 05/01/2025"),
    )
    assert result.value == date(2025, 1, 2)


def test_every_requested_field_is_returned() -> None:
    results = _extract(names=(FieldName.ADMISSION_DATE, FieldName.PATIENT_NAME))
    assert [r.field for r in results] == [FieldName.ADMISSION_DATE, FieldName.PATIENT_NAME]


def test_malformed_output_is_an_error() -> None:
    extractor = FieldExtractor(CannedAI({"values": []}), SETTINGS)
    factory, default = document_source_factory(DocumentType.DISCHARGE_SUMMARY, None)
    with pytest.raises(InvalidModelOutputError):
        extractor.extract_fields(
            DocumentType.DISCHARGE_SUMMARY, (FieldName.DIAGNOSIS,), CHUNKS, factory, default
        )


def test_terms_are_sourced_to_policy_page_and_section() -> None:
    chunks = (ParsedChunk("Specific illness: 24 months of continuous cover.", 2, "2.2"),)
    ai = CannedAI(
        {"fields": [_item("SPECIFIC_ILLNESS_WAITING_PERIOD", "24 months", 2, "24 months of")]}
    )
    terms = FieldExtractor(ai, SETTINGS).extract_terms(
        (PolicyTermName.SPECIFIC_ILLNESS_WAITING_PERIOD,), chunks, policy_source
    )
    sourced, located = terms[PolicyTermName.SPECIFIC_ILLNESS_WAITING_PERIOD]
    assert sourced.value == Duration.months(24)
    assert (sourced.source.page, sourced.source.section) == (2, "2.2")
    assert located.text == chunks[0].text
    assert POLICY_DEFAULT_SOURCE.page == 1


def test_document_text_is_page_marked_and_untrusted_text_is_passed_as_data() -> None:
    ai = CannedAI({"fields": []})
    factory, default = document_source_factory(DocumentType.CLAIM_FORM, None)
    FieldExtractor(ai, SETTINGS).extract_fields(
        DocumentType.CLAIM_FORM, (FieldName.PATIENT_NAME,), CHUNKS, factory, default
    )
    text = ai.variables[0]["document_text"]
    assert text.startswith("[Page 1]\n")
    assert "[Page 2]\n" in text
    assert ai.variables[0]["fields"] == "PATIENT_NAME"


def test_nothing_requested_means_no_model_call() -> None:
    ai = CannedAI({"fields": []})
    assert FieldExtractor(ai, SETTINGS).copy_values("X", [], CHUNKS) == {}
    assert ai.variables == []
