"""Rule group 6: cross-document checks (the consistency check).

Code decides every status. Comparison by field kind:

- PERSON_NAME: equal after normalisation -> CONSISTENT; same tokens with initials
  ("R. Kumar" / "Ramesh Kumar") or RapidFuzz score >= threshold -> LIKELY_SAME; else MISMATCH.
- IDENTIFIER: equal ignoring case, spaces and punctuation -> CONSISTENT; else MISMATCH.
- FREE_TEXT (diagnosis, treatment): equal -> CONSISTENT; score >= threshold -> LIKELY_SAME;
  else CANNOT_VERIFY (wording differs; a person or the explainer must review - never a
  MISMATCH, to avoid false alarms on medical wording).
- DATE / AMOUNT / DAY_COUNT: exact equality -> CONSISTENT; else MISMATCH.

A value missing in one document gives CANNOT_VERIFY, unless a MISMATCH exists anyway.
Also: stated length of stay vs admission/discharge dates, and admission/discharge dates vs the
policy period.
"""

from __future__ import annotations

import itertools
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final

from rapidfuzz import fuzz

from app.core.errors import InvalidInputError
from app.domain.entities import (
    ClaimContext,
    ConsistencyResult,
    ExtractedField,
    FieldValue,
    Finding,
    RuleSet,
)
from app.domain.enums import (
    CheckOutcome,
    ConsistencyStatus,
    FieldKind,
    FieldName,
    FindingType,
    ReasonCode,
    RuleGroup,
)
from app.domain.value_objects import DateRange, Money, Sourced

MIN_SCORE: Final = 0.0
MAX_SCORE: Final = 100.0
INITIAL_LENGTH: Final = 1
MIN_VALUES_TO_COMPARE: Final = 2

FIELD_KINDS: Final[Mapping[FieldName, FieldKind]] = MappingProxyType(
    {
        FieldName.PATIENT_NAME: FieldKind.PERSON_NAME,
        FieldName.POLICYHOLDER_NAME: FieldKind.PERSON_NAME,
        FieldName.POLICY_NUMBER: FieldKind.IDENTIFIER,
        FieldName.HOSPITAL_NAME: FieldKind.FREE_TEXT,
        FieldName.ADMISSION_DATE: FieldKind.DATE,
        FieldName.DISCHARGE_DATE: FieldKind.DATE,
        FieldName.POLICY_START_DATE: FieldKind.DATE,
        FieldName.POLICY_END_DATE: FieldKind.DATE,
        FieldName.LENGTH_OF_STAY_DAYS: FieldKind.DAY_COUNT,
        FieldName.DIAGNOSIS: FieldKind.FREE_TEXT,
        FieldName.TREATMENT: FieldKind.FREE_TEXT,
        FieldName.TOTAL_AMOUNT: FieldKind.AMOUNT,
    }
)
EXPECTED_TYPES: Final[Mapping[FieldKind, type]] = MappingProxyType(
    {
        FieldKind.PERSON_NAME: str,
        FieldKind.IDENTIFIER: str,
        FieldKind.FREE_TEXT: str,
        FieldKind.DATE: date,
        FieldKind.AMOUNT: Money,
        FieldKind.DAY_COUNT: int,
    }
)
# Honorifics dropped before comparing names (Indian and English usage).
NAME_TITLES: Final = frozenset(
    {"mr", "mrs", "ms", "miss", "dr", "shri", "sri", "smt", "kumari", "km", "master", "prof"}
)
DATES_CHECKED_AGAINST_POLICY: Final = (FieldName.ADMISSION_DATE, FieldName.DISCHARGE_DATE)

# Worst first; used to combine pairwise results.
STATUS_SEVERITY: Final = (
    ConsistencyStatus.MISMATCH,
    ConsistencyStatus.CANNOT_VERIFY,
    ConsistencyStatus.LIKELY_SAME,
    ConsistencyStatus.CONSISTENT,
)
REASON_BY_STATUS: Final[Mapping[ConsistencyStatus, ReasonCode]] = MappingProxyType(
    {
        ConsistencyStatus.CONSISTENT: ReasonCode.VALUES_AGREE,
        ConsistencyStatus.LIKELY_SAME: ReasonCode.VALUES_DIFFER_IN_FORM,
        ConsistencyStatus.MISMATCH: ReasonCode.VALUES_CONFLICT,
        ConsistencyStatus.CANNOT_VERIFY: ReasonCode.TEXT_DIFFERS_NEEDS_REVIEW,
    }
)
OUTCOME_BY_STATUS: Final[Mapping[ConsistencyStatus, CheckOutcome]] = MappingProxyType(
    {
        ConsistencyStatus.CONSISTENT: CheckOutcome.SATISFIED,
        ConsistencyStatus.LIKELY_SAME: CheckOutcome.SATISFIED,  # flagged for user confirmation
        ConsistencyStatus.MISMATCH: CheckOutcome.OPEN_CONDITION,  # an issue to fix before filing
        ConsistencyStatus.CANNOT_VERIFY: CheckOutcome.NOT_ASSESSABLE,
    }
)

_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class MatchingThresholds:
    """Similarity scores (0-100) at or above which values count as LIKELY_SAME (from settings)."""

    name_likely_same: float
    text_likely_same: float

    def __post_init__(self) -> None:
        for score in (self.name_likely_same, self.text_likely_same):
            if not MIN_SCORE <= score <= MAX_SCORE:
                msg = f"Matching thresholds must be between {MIN_SCORE} and {MAX_SCORE}"
                raise InvalidInputError(msg)


@dataclass(frozen=True, slots=True)
class _PairResult:
    status: ConsistencyStatus
    similarity: float | None = None


# ---------------------------------------------------------------- normalisation


def normalise_name(raw: str) -> tuple[str, ...]:
    tokens = _NON_WORD.sub(" ", raw.casefold()).split()
    return tuple(token for token in tokens if token not in NAME_TITLES)


def normalise_text(raw: str) -> str:
    return " ".join(_NON_WORD.sub(" ", raw.casefold()).split())


def normalise_identifier(raw: str) -> str:
    return _NON_WORD.sub("", raw).replace("_", "").upper()


def initials_compatible(left: tuple[str, ...], right: tuple[str, ...]) -> bool:
    """Same tokens in order, where a single letter may stand for a word starting with it."""
    if len(left) != len(right) or not left:
        return False
    return all(
        a == b
        or (len(a) == INITIAL_LENGTH and b.startswith(a))
        or (len(b) == INITIAL_LENGTH and a.startswith(b))
        for a, b in zip(left, right, strict=True)
    )


# ---------------------------------------------------------------- pairwise comparison


def _compare_names(left: str, right: str, thresholds: MatchingThresholds) -> _PairResult:
    a, b = normalise_name(left), normalise_name(right)
    score = float(fuzz.token_sort_ratio(" ".join(a), " ".join(b)))
    if a == b:
        return _PairResult(ConsistencyStatus.CONSISTENT, score)
    if initials_compatible(a, b) or score >= thresholds.name_likely_same:
        return _PairResult(ConsistencyStatus.LIKELY_SAME, score)
    return _PairResult(ConsistencyStatus.MISMATCH, score)


def _compare_text(left: str, right: str, thresholds: MatchingThresholds) -> _PairResult:
    a, b = normalise_text(left), normalise_text(right)
    score = float(fuzz.token_set_ratio(a, b))
    if a == b:
        return _PairResult(ConsistencyStatus.CONSISTENT, score)
    if score >= thresholds.text_likely_same:
        return _PairResult(ConsistencyStatus.LIKELY_SAME, score)
    return _PairResult(ConsistencyStatus.CANNOT_VERIFY, score)


def _compare_pair(
    kind: FieldKind, left: FieldValue, right: FieldValue, thresholds: MatchingThresholds
) -> _PairResult:
    if kind is FieldKind.PERSON_NAME:
        return _compare_names(str(left), str(right), thresholds)
    if kind is FieldKind.FREE_TEXT:
        return _compare_text(str(left), str(right), thresholds)
    if kind is FieldKind.IDENTIFIER:
        same = normalise_identifier(str(left)) == normalise_identifier(str(right))
    else:
        same = left == right
    return _PairResult(ConsistencyStatus.CONSISTENT if same else ConsistencyStatus.MISMATCH)


def _check_type(kind: FieldKind, item: ExtractedField) -> None:
    expected = EXPECTED_TYPES[kind]
    value = item.value
    wrong = value is not None and (
        not isinstance(value, expected) or (expected is int and isinstance(value, bool))
    )
    if wrong:
        msg = f"{item.field.value} must be a {expected.__name__} for comparison"
        raise InvalidInputError(msg)


# ---------------------------------------------------------------- public functions


def compare_field(
    field_name: FieldName, values: Sequence[ExtractedField], thresholds: MatchingThresholds
) -> ConsistencyResult:
    """Compare every pair of values for one field (values from different documents)."""
    kind = FIELD_KINDS[field_name]
    for item in values:
        _check_type(kind, item)
    present = [item.value for item in values if item.value is not None]
    pairs = [_compare_pair(kind, a, b, thresholds) for a, b in itertools.combinations(present, 2)]
    statuses = {pair.status for pair in pairs}
    status = next(
        (s for s in STATUS_SEVERITY if s in statuses),
        ConsistencyStatus.CONSISTENT,
    )
    reason = REASON_BY_STATUS[status]
    has_missing = len(present) < len(values)
    if (has_missing or len(present) < MIN_VALUES_TO_COMPARE) and (
        status is not ConsistencyStatus.MISMATCH
    ):
        status, reason = ConsistencyStatus.CANNOT_VERIFY, ReasonCode.VALUE_MISSING_IN_A_DOCUMENT
    scores = [pair.similarity for pair in pairs if pair.similarity is not None]
    return ConsistencyResult(
        field=field_name,
        status=status,
        reason=reason,
        values=tuple(values),
        similarity=min(scores) if scores else None,
    )


def check_stay_length(fields: Sequence[ExtractedField]) -> list[ConsistencyResult]:
    """Stated length of stay must match the dates, counted as nights or as inclusive days."""
    admission = _first_present(fields, FieldName.ADMISSION_DATE)
    discharge = _first_present(fields, FieldName.DISCHARGE_DATE)
    if admission is None or discharge is None:
        return []
    if not isinstance(admission.value, date) or not isinstance(discharge.value, date):
        return []  # wrong types are rejected by compare_field; nothing to derive here
    nights = (discharge.value - admission.value).days
    accepted = {nights, nights + 1}
    return [
        ConsistencyResult(
            field=FieldName.LENGTH_OF_STAY_DAYS,
            status=ConsistencyStatus.MISMATCH,
            reason=ReasonCode.STAY_LENGTH_DISAGREES_WITH_DATES,
            values=(stated, admission, discharge),
        )
        for stated in fields
        if stated.field is FieldName.LENGTH_OF_STAY_DAYS
        and isinstance(stated.value, int)
        and stated.value not in accepted
    ]


def check_dates_within_policy(
    fields: Sequence[ExtractedField], policy_period: Sourced[DateRange]
) -> list[ConsistencyResult]:
    period = policy_period.value
    policy_values = (
        ExtractedField(FieldName.POLICY_START_DATE, period.start, policy_period.source),
        ExtractedField(FieldName.POLICY_END_DATE, period.end, policy_period.source),
    )
    return [
        ConsistencyResult(
            field=item.field,
            status=ConsistencyStatus.MISMATCH,
            reason=ReasonCode.DATE_OUTSIDE_POLICY_PERIOD,
            values=(item, *policy_values),
        )
        for item in fields
        if item.field in DATES_CHECKED_AGAINST_POLICY
        and isinstance(item.value, date)
        and not period.contains(item.value)
    ]


def check_consistency(
    fields: Sequence[ExtractedField],
    thresholds: MatchingThresholds,
    policy_period: Sourced[DateRange] | None = None,
) -> tuple[ConsistencyResult, ...]:
    """All cross-document checks. Fields found in only one document are not compared."""
    by_field: dict[FieldName, list[ExtractedField]] = defaultdict(list)
    for item in fields:
        by_field[item.field].append(item)
    results = [
        compare_field(name, values, thresholds)
        for name, values in by_field.items()
        if len(values) >= MIN_VALUES_TO_COMPARE
    ]
    results.extend(check_stay_length(fields))
    if policy_period is not None:
        results.extend(check_dates_within_policy(fields, policy_period))
    return tuple(results)


def _first_present(fields: Sequence[ExtractedField], name: FieldName) -> ExtractedField | None:
    return next((f for f in fields if f.field is name and f.value is not None), None)


class CrossDocumentCheck:
    group = RuleGroup.CROSS_DOCUMENT

    def __init__(self, thresholds: MatchingThresholds) -> None:
        self._thresholds = thresholds

    def evaluate(self, context: ClaimContext, rules: RuleSet) -> tuple[Finding, ...]:
        del rules
        results = check_consistency(
            context.extracted_fields, self._thresholds, context.policy.policy_period
        )
        return tuple(to_finding(result) for result in results)


def to_finding(result: ConsistencyResult) -> Finding:
    return Finding(
        finding_type=FindingType.DOCUMENT_CONSISTENCY,
        outcome=OUTCOME_BY_STATUS[result.status],
        reason=result.reason,
        sources=tuple(dict.fromkeys(item.source for item in result.values)),
        requires_confirmation=result.status is ConsistencyStatus.LIKELY_SAME,
        details={
            "field": result.field.value,
            "status": result.status.value,
            "similarity": None if result.similarity is None else round(result.similarity, 1),
        },
    )
