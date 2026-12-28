"""Rule group 5: result rules. Pure functions that turn findings into the final band/result.

Pre-claim likelihood (in this order):
1. any confirmed blocking clause      -> UNLIKELY
2. otherwise any missing essential fact -> CANNOT_ESTIMATE
3. otherwise any open condition       -> UNCERTAIN
4. otherwise                          -> LIKELY
   ...but only if at least one check reached a sourced conclusion; with nothing assessed the
   system abstains (CANNOT_ESTIMATE).

Post-claim result (in this order):
1. the cited clause was not found in the policy             -> CANNOT_ASSESS
2. a letter statement is contradicted by the papers/policy,
   or the rules show the stated basis does not hold          -> GROUNDS_TO_CHALLENGE
3. the stated basis is confirmed by the rules (BLOCKING)    -> APPEARS_JUSTIFIED
4. otherwise (missing/open/not checkable)                    -> CANNOT_ASSESS
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from types import MappingProxyType
from typing import Final

from app.domain.entities import Finding
from app.domain.enums import (
    CheckOutcome,
    FindingType,
    LetterAuditStatus,
    Likelihood,
    PostClaimResult,
    RejectionBasis,
)
from app.domain.rules.base import most_severe

DECISIVE_OUTCOMES: Final = frozenset(
    {CheckOutcome.SATISFIED, CheckOutcome.BLOCKING, CheckOutcome.OPEN_CONDITION}
)

# Which findings speak to each kind of rejection reason.
FINDING_TYPES_BY_BASIS: Final[Mapping[RejectionBasis, frozenset[FindingType]]] = MappingProxyType(
    {
        RejectionBasis.POLICY_NOT_ACTIVE: frozenset({FindingType.POLICY_STATUS}),
        RejectionBasis.WAITING_PERIOD: frozenset({FindingType.WAITING_PERIOD}),
        RejectionBasis.PRE_EXISTING_DISEASE: frozenset({FindingType.WAITING_PERIOD}),
        RejectionBasis.NON_DISCLOSURE: frozenset({FindingType.MORATORIUM}),
        RejectionBasis.EXCLUSION: frozenset({FindingType.EXCLUSION}),
        RejectionBasis.SUM_INSURED_EXHAUSTED: frozenset({FindingType.SUM_INSURED}),
        RejectionBasis.OTHER: frozenset(),
    }
)


def decide_likelihood(findings: Iterable[Finding]) -> Likelihood:
    outcomes = {finding.outcome for finding in findings}
    if CheckOutcome.BLOCKING in outcomes:
        return Likelihood.UNLIKELY
    if CheckOutcome.MISSING_INFORMATION in outcomes:
        return Likelihood.CANNOT_ESTIMATE
    if CheckOutcome.OPEN_CONDITION in outcomes:
        return Likelihood.UNCERTAIN
    if outcomes & DECISIVE_OUTCOMES:
        return Likelihood.LIKELY
    return Likelihood.CANNOT_ESTIMATE


def assess_rejection_basis(basis: RejectionBasis, findings: Iterable[Finding]) -> CheckOutcome:
    """What the rules say about the insurer's stated basis, from the policyholder's view.

    BLOCKING = the basis holds; SATISFIED = it does not hold; NOT_APPLICABLE = no rule covers
    this kind of reason (e.g. medical necessity) or nothing relevant was evaluated.
    """
    relevant_types = FINDING_TYPES_BY_BASIS[basis]
    relevant = [finding.outcome for finding in findings if finding.finding_type in relevant_types]
    outcome = most_severe(relevant)
    if outcome is None or outcome is CheckOutcome.NOT_ASSESSABLE:
        return CheckOutcome.NOT_APPLICABLE
    return outcome


# What the rules say about a basis -> how the letter's statement on that basis is marked.
AUDIT_STATUS_BY_BASIS_OUTCOME: Final[Mapping[CheckOutcome, LetterAuditStatus]] = MappingProxyType(
    {
        CheckOutcome.BLOCKING: LetterAuditStatus.SUPPORTED,
        CheckOutcome.SATISFIED: LetterAuditStatus.CONTRADICTED,
    }
)


def audit_status_for(basis_outcome: CheckOutcome) -> LetterAuditStatus:
    """SUPPORTED if the rules confirm the basis, CONTRADICTED if they show it does not hold,
    otherwise CANNOT_VERIFY (missing facts, open conditions, or no rule for this basis)."""
    return AUDIT_STATUS_BY_BASIS_OUTCOME.get(basis_outcome, LetterAuditStatus.CANNOT_VERIFY)


def decide_post_claim_result(
    *,
    clause_located: bool,
    basis_outcome: CheckOutcome,
    letter_audit: Sequence[LetterAuditStatus],
) -> PostClaimResult:
    if not clause_located:
        return PostClaimResult.CANNOT_ASSESS
    if LetterAuditStatus.CONTRADICTED in letter_audit or basis_outcome is CheckOutcome.SATISFIED:
        return PostClaimResult.GROUNDS_TO_CHALLENGE
    if basis_outcome is CheckOutcome.BLOCKING:
        return PostClaimResult.APPEARS_JUSTIFIED
    return PostClaimResult.CANNOT_ASSESS
