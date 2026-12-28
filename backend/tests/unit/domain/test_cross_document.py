"""Consistency check across claim papers. All names and values are synthetic."""

from __future__ import annotations

from datetime import date

import pytest

from app.core.errors import InvalidInputError
from app.domain.entities import ExtractedField, FieldValue, PolicyFacts
from app.domain.enums import (
    CheckOutcome,
    ConsistencyStatus,
    DocumentType,
    FieldName,
    ReasonCode,
)
from app.domain.rules.cross_document import (
    CrossDocumentCheck,
    MatchingThresholds,
    check_consistency,
    compare_field,
    initials_compatible,
    normalise_identifier,
    normalise_name,
)
from app.domain.value_objects import Money, SourceRef
from tests.unit.domain.builders import THRESHOLDS, active_policy, context, make_rule_set

BILL = DocumentType.HOSPITAL_BILL
SUMMARY = DocumentType.DISCHARGE_SUMMARY
CLAIM_FORM = DocumentType.CLAIM_FORM


def _field(
    name: FieldName, value: FieldValue | None, doc: DocumentType = BILL, page: int = 1
) -> ExtractedField:
    return ExtractedField(name, value, SourceRef.document_page(doc, page))


def _status(name: FieldName, *pairs: tuple[FieldValue | None, DocumentType]) -> ConsistencyStatus:
    values = [_field(name, value, doc) for value, doc in pairs]
    return compare_field(name, values, THRESHOLDS).status


class TestNames:
    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            ("Ramesh Kumar", "ramesh  kumar", ConsistencyStatus.CONSISTENT),
            ("Mr. Ramesh Kumar", "Ramesh Kumar", ConsistencyStatus.CONSISTENT),
            ("Smt. Asha Devi", "ASHA DEVI", ConsistencyStatus.CONSISTENT),
            ("R. Kumar", "Ramesh Kumar", ConsistencyStatus.LIKELY_SAME),
            ("Kumar Ramesh", "Ramesh Kumar", ConsistencyStatus.LIKELY_SAME),
            ("Ramesh Kumaar", "Ramesh Kumar", ConsistencyStatus.LIKELY_SAME),
            ("Suresh Patel", "Ramesh Kumar", ConsistencyStatus.MISMATCH),
            ("S. Kumar", "Ramesh Kumar", ConsistencyStatus.MISMATCH),
        ],
    )
    def test_name_comparison(self, left: str, right: str, expected: ConsistencyStatus) -> None:
        assert _status(FieldName.PATIENT_NAME, (left, BILL), (right, SUMMARY)) is expected

    def test_normalisation(self) -> None:
        assert normalise_name("Dr. R.K. Sharma") == ("r", "k", "sharma")

    def test_initials_require_same_token_count(self) -> None:
        assert not initials_compatible(("r", "kumar"), ("ramesh", "k", "kumar"))
        assert not initials_compatible((), ())


class TestOtherKinds:
    def test_identifier_ignores_case_spaces_and_punctuation(self) -> None:
        assert normalise_identifier("hp-2025 / 0001") == "HP20250001"
        assert (
            _status(FieldName.POLICY_NUMBER, ("HP-2025-0001", BILL), ("hp 2025 0001", SUMMARY))
            is ConsistencyStatus.CONSISTENT
        )
        assert (
            _status(FieldName.POLICY_NUMBER, ("HP-2025-0001", BILL), ("HP-2025-0002", SUMMARY))
            is ConsistencyStatus.MISMATCH
        )

    def test_dates_must_be_equal(self) -> None:
        assert (
            _status(
                FieldName.ADMISSION_DATE, (date(2026, 3, 10), BILL), (date(2026, 3, 11), SUMMARY)
            )
            is ConsistencyStatus.MISMATCH
        )

    def test_amounts_must_be_equal(self) -> None:
        assert (
            _status(
                FieldName.TOTAL_AMOUNT, (Money.of(60000), BILL), (Money.of("60000.00"), CLAIM_FORM)
            )
            is ConsistencyStatus.CONSISTENT
        )

    def test_diagnosis_wording_difference_is_never_a_mismatch(self) -> None:
        status = _status(
            FieldName.DIAGNOSIS, ("Senile cataract, left eye", BILL), ("Hernia repair", SUMMARY)
        )
        assert status is ConsistencyStatus.CANNOT_VERIFY

    def test_diagnosis_minor_variation_is_likely_same(self) -> None:
        status = _status(
            FieldName.DIAGNOSIS,
            ("Cataract left eye", BILL),
            ("Cataract, left eye (senile)", SUMMARY),
        )
        assert status is ConsistencyStatus.LIKELY_SAME


class TestMissingValues:
    def test_missing_in_one_document_cannot_verify(self) -> None:
        result = compare_field(
            FieldName.PATIENT_NAME,
            [
                _field(FieldName.PATIENT_NAME, "Ramesh Kumar"),
                _field(FieldName.PATIENT_NAME, None, SUMMARY),
            ],
            THRESHOLDS,
        )
        assert (result.status, result.reason) == (
            ConsistencyStatus.CANNOT_VERIFY,
            ReasonCode.VALUE_MISSING_IN_A_DOCUMENT,
        )

    def test_mismatch_wins_over_missing(self) -> None:
        values = [
            _field(FieldName.ADMISSION_DATE, date(2026, 3, 10)),
            _field(FieldName.ADMISSION_DATE, date(2026, 3, 12), SUMMARY),
            _field(FieldName.ADMISSION_DATE, None, CLAIM_FORM),
        ]
        assert compare_field(FieldName.ADMISSION_DATE, values, THRESHOLDS).status is (
            ConsistencyStatus.MISMATCH
        )

    def test_wrong_value_type_is_rejected(self) -> None:
        with pytest.raises(InvalidInputError, match="ADMISSION_DATE"):
            compare_field(
                FieldName.ADMISSION_DATE,
                [
                    _field(FieldName.ADMISSION_DATE, "10/03/2026"),
                    _field(FieldName.ADMISSION_DATE, None),
                ],
                THRESHOLDS,
            )

    def test_bool_is_not_a_day_count(self) -> None:
        with pytest.raises(InvalidInputError):
            compare_field(
                FieldName.LENGTH_OF_STAY_DAYS,
                [_field(FieldName.LENGTH_OF_STAY_DAYS, True)],
                THRESHOLDS,
            )


class TestStayLengthAndPolicyDates:
    ADMIT = _field(FieldName.ADMISSION_DATE, date(2026, 3, 10), SUMMARY)
    DISCHARGE = _field(FieldName.DISCHARGE_DATE, date(2026, 3, 13), SUMMARY)

    def test_project_document_example(self) -> None:
        # Bill says 4 days, summary says 3 days: a MISMATCH citing both documents and pages.
        bill = _field(FieldName.LENGTH_OF_STAY_DAYS, 4, BILL, page=3)
        summary = _field(FieldName.LENGTH_OF_STAY_DAYS, 3, SUMMARY, page=1)
        (result,) = check_consistency([bill, summary], THRESHOLDS)
        assert result.status is ConsistencyStatus.MISMATCH
        assert [v.source.page for v in result.values] == [3, 1]

    @pytest.mark.parametrize("stated", [3, 4])
    def test_nights_or_inclusive_days_both_accepted(self, stated: int) -> None:
        fields = [self.ADMIT, self.DISCHARGE, _field(FieldName.LENGTH_OF_STAY_DAYS, stated)]
        assert check_consistency(fields, THRESHOLDS) == ()

    def test_stay_length_disagreeing_with_dates(self) -> None:
        fields = [self.ADMIT, self.DISCHARGE, _field(FieldName.LENGTH_OF_STAY_DAYS, 6)]
        (result,) = check_consistency(fields, THRESHOLDS)
        assert result.reason is ReasonCode.STAY_LENGTH_DISAGREES_WITH_DATES

    def test_dates_outside_policy_period(self) -> None:
        period = active_policy(date(2026, 3, 11), date(2027, 3, 10), page=1)
        results = check_consistency([self.ADMIT, self.DISCHARGE], THRESHOLDS, period)
        (outside,) = results
        assert outside.reason is ReasonCode.DATE_OUTSIDE_POLICY_PERIOD
        assert outside.values[0] == self.ADMIT
        assert outside.values[1].source.document_type is DocumentType.POLICY

    def test_single_document_fields_are_not_compared(self) -> None:
        assert check_consistency([_field(FieldName.PATIENT_NAME, "A B")], THRESHOLDS) == ()


class TestFindings:
    def test_statuses_map_to_outcomes(self) -> None:
        fields = [
            _field(FieldName.PATIENT_NAME, "R. Kumar", BILL, 2),
            _field(FieldName.PATIENT_NAME, "Ramesh Kumar", SUMMARY, 1),
            _field(FieldName.LENGTH_OF_STAY_DAYS, 4, BILL, 3),
            _field(FieldName.LENGTH_OF_STAY_DAYS, 3, SUMMARY, 1),
        ]
        findings = CrossDocumentCheck(THRESHOLDS).evaluate(context(fields=fields), make_rule_set())
        by_field = {f.details["field"]: f for f in findings}
        name = by_field[FieldName.PATIENT_NAME.value]
        assert name.outcome is CheckOutcome.SATISFIED
        assert name.requires_confirmation
        assert len(name.sources) == 2
        stay = by_field[FieldName.LENGTH_OF_STAY_DAYS.value]
        assert stay.outcome is CheckOutcome.OPEN_CONDITION

    def test_uses_policy_period_from_context(self) -> None:
        period = active_policy(date(2027, 1, 1), date(2027, 12, 31))
        ctx = context(
            policy=PolicyFacts(policy_period=period),
            fields=[_field(FieldName.ADMISSION_DATE, date(2026, 3, 10))],
        )
        (finding,) = CrossDocumentCheck(THRESHOLDS).evaluate(ctx, make_rule_set())
        assert finding.reason is ReasonCode.DATE_OUTSIDE_POLICY_PERIOD


@pytest.mark.parametrize("bad", [-1.0, 100.1])
def test_thresholds_are_validated(bad: float) -> None:
    with pytest.raises(InvalidInputError):
        MatchingThresholds(name_likely_same=bad, text_likely_same=80.0)
