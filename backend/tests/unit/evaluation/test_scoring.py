from __future__ import annotations

import pytest

from app.domain.enums import (
    CheckOutcome,
    ConsistencyStatus,
    FieldName,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
)
from tests.evaluation.case_set import EvaluationCase, load_case_set
from tests.evaluation.scoring import (
    BaselineEntry,
    RetrievalResult,
    SystemOutcome,
    score_baseline,
    score_case,
    summarise,
    summarise_retrieval,
)
from tests.unit.evaluation.reports import finding, mismatch, report, statement


def _case(case_id: str) -> EvaluationCase:
    return load_case_set().select([case_id])[0]


def test_a_matching_report_scores_every_check() -> None:
    case = _case("PRE-09")  # UNCERTAIN, WAITING_PERIOD/SPECIFIC_ILLNESS satisfied, POLICY_NUMBER
    produced = report(
        Likelihood.UNCERTAIN,
        findings=[
            finding(FindingType.WAITING_PERIOD, CheckOutcome.SATISFIED, kind="SPECIFIC_ILLNESS")
        ],
        consistency=[mismatch(FieldName.POLICY_NUMBER)],
    )
    score = score_case(case, SystemOutcome(case.id, produced))
    assert score.result_match
    assert (score.findings_matched, score.findings_expected) == (1, 1)
    assert score.planted_found == (FieldName.POLICY_NUMBER,)
    assert score.false_alarms == ()
    assert score.sources.sourced == 1
    assert score.letter_audit_match is None


def test_a_wrong_kind_or_outcome_does_not_count_as_the_expected_finding() -> None:
    case = _case("PRE-09")
    produced = report(
        Likelihood.LIKELY,
        findings=[finding(FindingType.WAITING_PERIOD, CheckOutcome.SATISFIED, kind="INITIAL")],
        consistency=[mismatch(FieldName.HOSPITAL_NAME)],
    )
    score = score_case(case, SystemOutcome(case.id, produced))
    assert not score.result_match
    assert score.missing_findings == ("WAITING_PERIOD/SPECIFIC_ILLNESS:SATISFIED",)
    assert score.planted_found == ()
    assert score.false_alarms == (FieldName.HOSPITAL_NAME,)


def test_please_confirm_values_are_not_false_alarms() -> None:
    case = _case("PRE-01")
    produced = report(
        Likelihood.LIKELY,
        consistency=[mismatch(FieldName.PATIENT_NAME, ConsistencyStatus.LIKELY_SAME)],
    )
    assert score_case(case, SystemOutcome(case.id, produced)).false_alarms == ()


def test_a_blocking_case_rated_likely_is_counted() -> None:
    case = _case("PRE-02")
    score = score_case(case, SystemOutcome(case.id, report(Likelihood.LIKELY)))
    assert score.blocking_rated_likely
    assert summarise([score]).blocking_rated_likely == 1
    assert summarise([score]).targets_met["blocking_rated_likely"] is False


def test_unsourced_findings_are_split_into_marked_and_violations() -> None:
    case = _case("PRE-01")
    produced = report(
        Likelihood.CANNOT_ESTIMATE,
        findings=[
            finding(FindingType.POLICY_STATUS, CheckOutcome.MISSING_INFORMATION, sourced=False),
            finding(FindingType.EXCLUSION, CheckOutcome.BLOCKING, sourced=False),
            finding(FindingType.SUM_INSURED, CheckOutcome.SATISFIED),
        ],
    )
    counts = score_case(case, SystemOutcome(case.id, produced)).sources
    assert (counts.total, counts.sourced, counts.marked_not_assessed, counts.unsourced) == (
        3,
        1,
        1,
        1,
    )


def test_letter_audit_labels_must_all_appear() -> None:
    case = _case("POST-02")  # expects CONTRADICTED
    good = report(
        PostClaimResult.GROUNDS_TO_CHALLENGE,
        letter_audit=[statement(LetterAuditStatus.CONTRADICTED)],
    )
    bad = report(
        PostClaimResult.CANNOT_ASSESS, letter_audit=[statement(LetterAuditStatus.CANNOT_VERIFY)]
    )
    assert score_case(case, SystemOutcome(case.id, good)).letter_audit_match is True
    assert score_case(case, SystemOutcome(case.id, bad)).letter_audit_match is False


def test_a_failed_case_scores_as_a_miss_with_its_error() -> None:
    case = _case("POST-01")
    score = score_case(case, SystemOutcome(case.id, None, "RATE_LIMITED"))
    assert not score.result_match
    assert score.error == "RATE_LIMITED"
    assert score.letter_audit_match is False
    summary = summarise([score])
    assert summary.errors == 1
    assert summary.result_match.value == 0


def test_summary_rates_and_targets() -> None:
    pre, post = _case("PRE-10"), _case("POST-01")
    scores = [
        score_case(
            pre,
            SystemOutcome(
                pre.id,
                report(
                    Likelihood.UNCERTAIN,
                    findings=[finding(FindingType.CO_PAYMENT, CheckOutcome.SATISFIED)],
                    consistency=[mismatch(FieldName.PATIENT_NAME)],
                ),
            ),
        ),
        score_case(post, SystemOutcome(post.id, report(PostClaimResult.CANNOT_ASSESS))),
    ]
    summary = summarise(scores)
    assert (summary.result_match.hits, summary.result_match.total) == (1, 2)
    assert summary.result_match_pre.value == 1
    assert summary.result_match_post.value == 0
    assert (summary.planted_found.hits, summary.planted_found.total) == (1, 2)
    assert summary.targets_met["result_match"] is False
    assert summary.targets_met["unsourced_findings"] is True


def test_retrieval_rank_hit_rate_and_mrr() -> None:
    results = [
        RetrievalResult("PRE-01", "q", "hybrid", (3,), (3, 5)),
        RetrievalResult("PRE-02", "q", "hybrid", (3,), (5, 3)),
        RetrievalResult("PRE-01", "q", "dense", (3,), (1, 2)),
        RetrievalResult("PRE-02", "q", "dense", (3,), (3,)),
    ]
    assert [r.rank for r in results] == [1, 2, None, 1]
    by_mode = {s.mode: s for s in summarise_retrieval(results)}
    assert by_mode["hybrid"].hit_rate.value == 1
    assert by_mode["hybrid"].mean_reciprocal_rank == pytest.approx(0.75)
    assert by_mode["dense"].hit_rate.value == 0.5
    assert by_mode["dense"].mean_reciprocal_rank == pytest.approx(0.5)


def test_baseline_scoring_counts_found_and_false_alarms() -> None:
    case = _case("PRE-10")  # planted PATIENT_NAME and TOTAL_AMOUNT
    entry = BaselineEntry("UNCERTAIN", (FieldName.PATIENT_NAME, FieldName.HOSPITAL_NAME))
    score = score_baseline(case, entry)
    assert score.result_match
    assert (score.planted_found, score.planted, score.false_alarms) == (1, 2, 1)
