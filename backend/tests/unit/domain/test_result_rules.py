from __future__ import annotations

import pytest

from app.domain.entities import Finding
from app.domain.enums import (
    CheckOutcome,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
    ReasonCode,
    RejectionBasis,
)
from app.domain.rules.result_rules import (
    FINDING_TYPES_BY_BASIS,
    assess_rejection_basis,
    audit_status_for,
    decide_likelihood,
    decide_post_claim_result,
)
from tests.unit.domain.builders import policy_page

Out = CheckOutcome


def _finding(
    outcome: CheckOutcome, finding_type: FindingType = FindingType.WAITING_PERIOD
) -> Finding:
    sources = (
        (policy_page(1),) if outcome in (Out.SATISFIED, Out.BLOCKING, Out.OPEN_CONDITION) else ()
    )
    return Finding(finding_type, outcome, ReasonCode.WAITING_PERIOD_COMPLETE, sources)


class TestLikelihood:
    @pytest.mark.parametrize(
        ("outcomes", "expected"),
        [
            ([Out.BLOCKING, Out.MISSING_INFORMATION, Out.OPEN_CONDITION], Likelihood.UNLIKELY),
            (
                [Out.MISSING_INFORMATION, Out.OPEN_CONDITION, Out.SATISFIED],
                Likelihood.CANNOT_ESTIMATE,
            ),
            ([Out.OPEN_CONDITION, Out.SATISFIED], Likelihood.UNCERTAIN),
            ([Out.SATISFIED, Out.NOT_APPLICABLE, Out.NOT_ASSESSABLE], Likelihood.LIKELY),
            ([], Likelihood.CANNOT_ESTIMATE),
            ([Out.NOT_APPLICABLE, Out.NOT_ASSESSABLE], Likelihood.CANNOT_ESTIMATE),
        ],
    )
    def test_result_rules_in_order(
        self, outcomes: list[CheckOutcome], expected: Likelihood
    ) -> None:
        assert decide_likelihood(_finding(o) for o in outcomes) is expected

    def test_never_returns_a_percentage(self) -> None:
        assert {member.value for member in Likelihood} == {
            "LIKELY",
            "UNCERTAIN",
            "UNLIKELY",
            "CANNOT_ESTIMATE",
        }


class TestRejectionBasis:
    def test_every_basis_is_mapped(self) -> None:
        assert set(FINDING_TYPES_BY_BASIS) == set(RejectionBasis)

    def test_uses_only_relevant_findings(self) -> None:
        findings = [_finding(Out.SATISFIED), _finding(Out.BLOCKING, FindingType.EXCLUSION)]
        assert assess_rejection_basis(RejectionBasis.WAITING_PERIOD, findings) is Out.SATISFIED

    def test_most_severe_relevant_outcome(self) -> None:
        findings = [_finding(Out.SATISFIED), _finding(Out.BLOCKING)]
        assert assess_rejection_basis(RejectionBasis.WAITING_PERIOD, findings) is Out.BLOCKING

    def test_nothing_relevant_is_not_applicable(self) -> None:
        assert assess_rejection_basis(RejectionBasis.OTHER, [_finding(Out.BLOCKING)]) is (
            Out.NOT_APPLICABLE
        )
        not_assessable = [_finding(Out.NOT_ASSESSABLE, FindingType.MORATORIUM)]
        assert assess_rejection_basis(RejectionBasis.NON_DISCLOSURE, not_assessable) is (
            Out.NOT_APPLICABLE
        )


SUPPORTED, CONTRADICTED, UNVERIFIABLE = (
    LetterAuditStatus.SUPPORTED,
    LetterAuditStatus.CONTRADICTED,
    LetterAuditStatus.CANNOT_VERIFY,
)


@pytest.mark.parametrize(
    ("located", "basis", "audit", "expected"),
    [
        (False, Out.SATISFIED, [CONTRADICTED], PostClaimResult.CANNOT_ASSESS),
        (True, Out.BLOCKING, [CONTRADICTED], PostClaimResult.GROUNDS_TO_CHALLENGE),
        (True, Out.SATISFIED, [SUPPORTED], PostClaimResult.GROUNDS_TO_CHALLENGE),
        (True, Out.BLOCKING, [SUPPORTED, UNVERIFIABLE], PostClaimResult.APPEARS_JUSTIFIED),
        (True, Out.OPEN_CONDITION, [SUPPORTED], PostClaimResult.CANNOT_ASSESS),
        (True, Out.MISSING_INFORMATION, [], PostClaimResult.CANNOT_ASSESS),
        (True, Out.NOT_APPLICABLE, [SUPPORTED], PostClaimResult.CANNOT_ASSESS),
    ],
)
def test_post_claim_result(
    located: bool,
    basis: CheckOutcome,
    audit: list[LetterAuditStatus],
    expected: PostClaimResult,
) -> None:
    result = decide_post_claim_result(
        clause_located=located, basis_outcome=basis, letter_audit=audit
    )
    assert result is expected


class TestLetterAuditStatus:
    @pytest.mark.parametrize(
        ("outcome", "expected"),
        [
            (Out.BLOCKING, LetterAuditStatus.SUPPORTED),
            (Out.SATISFIED, LetterAuditStatus.CONTRADICTED),
            (Out.OPEN_CONDITION, LetterAuditStatus.CANNOT_VERIFY),
            (Out.MISSING_INFORMATION, LetterAuditStatus.CANNOT_VERIFY),
            (Out.NOT_APPLICABLE, LetterAuditStatus.CANNOT_VERIFY),
        ],
    )
    def test_status_follows_basis_outcome(
        self, outcome: CheckOutcome, expected: LetterAuditStatus
    ) -> None:
        assert audit_status_for(outcome) is expected
