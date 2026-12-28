"""Running the evaluation cases through the real services, and the retrieval comparison.

Cases go through the same services as the API (pre-claim and post-claim analysis), so the whole
pipeline is measured. Each evaluation case is deleted at the end of the run, together with any
evaluation policy index no other case uses, so the run leaves the user's saved cases unchanged.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final, Protocol

from app.core.errors import AppError
from app.core.logging import CONTEXT_KEY
from app.domain.analysis_config import TREATMENT_PLACEHOLDER, AnalysisConfig
from app.domain.entities import Case
from app.domain.enums import CaseStage
from app.domain.ports import CaseRepository, DenseVector, RetrievedChunk, SparseVector
from app.infrastructure.vector.qdrant_store import QdrantStore
from app.services.case_service import CaseService
from app.services.case_workflow import AnalysisUploads
from app.services.policy_index import PolicyIndexingService, RetrievalService
from app.services.postclaim_service import PostClaimDetails, PostClaimService
from app.services.preclaim_service import PreClaimDetails, PreClaimService
from app.services.report import AnalysisReport
from app.services.uploads import PDF_CONTENT_TYPE, ClaimUpload, UploadedFile
from tests.evaluation.case_set import (
    CaseDetailsSpec,
    CaseSet,
    EvaluationCase,
    PaperSpec,
    PolicySpec,
    RetrievalCheck,
)
from tests.evaluation.documents import paper_pdf, policy_pdf
from tests.evaluation.scoring import RetrievalResult, SystemOutcome

logger = logging.getLogger(__name__)

HYBRID: Final = "hybrid"
DENSE_ONLY: Final = "dense"


class DenseOnlyStore(QdrantStore):
    """The Qdrant store with hybrid search replaced by dense-only search (evaluation baseline)."""

    def search(
        self, policy_id: str, dense: DenseVector, sparse: SparseVector, limit: int
    ) -> list[RetrievedChunk]:
        del sparse
        return self.search_dense(policy_id, dense, limit)


class Renderer(Protocol):
    def policy(self, key: str, spec: PolicySpec) -> bytes: ...

    def paper(self, case_id: str, index: int, spec: PaperSpec) -> bytes: ...


@dataclass(slots=True)
class PdfRenderer:
    """Renders the synthetic PDFs; each policy once per run, so every case shares its index."""

    _policies: dict[str, bytes] = field(default_factory=dict)

    def policy(self, key: str, spec: PolicySpec) -> bytes:
        if key not in self._policies:
            self._policies[key] = policy_pdf(spec)
        return self._policies[key]

    def paper(self, case_id: str, index: int, spec: PaperSpec) -> bytes:
        del case_id, index
        return paper_pdf(spec)


@dataclass(frozen=True, slots=True)
class AnalysisServices:
    preclaim: PreClaimService
    postclaim: PostClaimService
    cases: CaseService


def _pre_claim_details(details: CaseDetailsSpec) -> PreClaimDetails:
    return PreClaimDetails(
        treatment=details.treatment or "",
        planned_date=details.planned_date,
        estimated_cost=details.estimated_cost,
        room_rent_per_day=details.room_rent_per_day,
        stay_days=details.stay_days,
        pre_existing_condition=details.pre_existing_condition,
        accident=details.accident,
        non_disclosure_concern=details.non_disclosure_concern,
    )


def _post_claim_details(details: CaseDetailsSpec) -> PostClaimDetails:
    return PostClaimDetails(
        treatment=details.treatment,
        pre_existing_condition=details.pre_existing_condition,
        room_rent_per_day=details.room_rent_per_day,
    )


class CaseRunner:
    def __init__(self, case_set: CaseSet, services: AnalysisServices, renderer: Renderer) -> None:
        self._case_set = case_set
        self._services = services
        self._renderer = renderer
        self._created: list[uuid.UUID] = []

    def uploads(self, case: EvaluationCase) -> AnalysisUploads:
        spec = self._case_set.policies[case.policy]
        policy = self._renderer.policy(case.policy, spec)
        papers = tuple(
            ClaimUpload(
                UploadedFile(
                    f"{case.id.lower()}-{index}.pdf",
                    PDF_CONTENT_TYPE,
                    self._renderer.paper(case.id, index, paper),
                ),
                paper.type,
            )
            for index, paper in enumerate(case.papers, start=1)
        )
        return AnalysisUploads(
            policy=UploadedFile(spec.file_name, PDF_CONTENT_TYPE, policy),
            policy_id=None,
            documents=papers,
        )

    def run(self, case: EvaluationCase) -> SystemOutcome:
        services = self._services
        created = services.cases.create(case.stage)
        self._created.append(created.id)
        uploads = self.uploads(case)
        try:
            result: Case = (
                services.preclaim.analyse(created.id, uploads, _pre_claim_details(case.details))
                if case.stage is CaseStage.PRE_CLAIM
                else services.postclaim.analyse(
                    created.id, uploads, _post_claim_details(case.details)
                )
            )
        except AppError as exc:
            logger.warning(
                "Evaluation case failed",
                extra={CONTEXT_KEY: {"case": case.id, "code": exc.code.value}},
            )
            return SystemOutcome(case.id, None, exc.code.value)
        report = None if result.report is None else AnalysisReport.model_validate(result.report)
        return SystemOutcome(case.id, report)

    def cleanup(self) -> None:
        """Delete every case this run created (their policy indexes go when no case uses them)."""
        for case_id in self._created:
            self._services.cases.delete(case_id)
        self._created.clear()


# ---------------------------------------------------------------- retrieval comparison


def retrieval_query(check: RetrievalCheck, case: EvaluationCase, config: AnalysisConfig) -> str:
    if check.query is not None:
        return check.query
    if check.topic is None:  # pragma: no cover - the schema requires one of the two
        msg = "retrieval check without topic or query"
        raise ValueError(msg)
    template = config.retrieval_queries[check.topic]
    return template.replace(TREATMENT_PLACEHOLDER, case.details.treatment or "")


@dataclass(frozen=True, slots=True)
class RetrievalComparison:
    indexing: PolicyIndexingService
    retrievals: Mapping[str, RetrievalService]
    config: AnalysisConfig
    repository: CaseRepository

    def run(
        self, case_set: CaseSet, cases: Sequence[EvaluationCase], renderer: Renderer
    ) -> list[RetrievalResult]:
        policy_ids: dict[str, str] = {}
        results: list[RetrievalResult] = []
        try:
            for case in cases:
                if case.policy not in policy_ids:
                    data = renderer.policy(case.policy, case_set.policies[case.policy])
                    spec = case_set.policies[case.policy]
                    policy_ids[case.policy] = self.indexing.ingest(data, spec.file_name).policy_id
                for check in case.labels.retrieval:
                    query = retrieval_query(check, case, self.config)
                    for mode, retrieval in self.retrievals.items():
                        chunks = retrieval.search(policy_ids[case.policy], query)
                        results.append(
                            RetrievalResult(
                                case_id=case.id,
                                query=query,
                                mode=mode,
                                relevant_pages=tuple(check.pages),
                                retrieved_pages=tuple(chunk.page for chunk in chunks),
                            )
                        )
        finally:
            self.drop_unused(policy_ids.values())
        return results

    def drop_unused(self, policy_ids: Iterable[str]) -> None:
        """Remove evaluation policy indexes that no saved case uses."""
        for policy_id in policy_ids:
            if not self.repository.count_cases_with_policy(policy_id):
                self.indexing.remove(policy_id)
