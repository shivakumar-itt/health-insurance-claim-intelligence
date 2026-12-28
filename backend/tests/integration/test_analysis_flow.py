"""Pre-claim analysis end to end on the real adapters (Docling, FastEmbed, Qdrant, PostgreSQL,
local storage) with a scripted language model: no API key, nothing sent outside this machine."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import sessionmaker

from app.container import index_version
from app.core.settings import Settings
from app.domain.enums import CaseStatus, DocumentType, FindingType, Likelihood
from app.domain.rules.cross_document import MatchingThresholds
from app.domain.rules.engine import RulesEngine, default_checks
from app.infrastructure.db.models import AuditLogRecord, ExtractedFieldRecord, FindingRecord
from app.infrastructure.db.repositories import SqlCaseRepository
from app.infrastructure.embeddings.bge_embedder import BgeEmbedder
from app.infrastructure.embeddings.bm25_embedder import Bm25Embedder
from app.infrastructure.rules.yaml_rule_repository import YamlRuleRepository
from app.infrastructure.storage.local_file_storage import LocalFileStorage
from app.infrastructure.vector.qdrant_store import QdrantStore
from app.services.analysis_common import AnalysisToolkit
from app.services.case_service import CaseService
from app.services.case_workflow import AnalysisUploads, CaseWorkflow
from app.services.clause_check import ClauseChecker
from app.services.explainer import Explainer
from app.services.field_extraction import ExtractionSettings, FieldExtractor
from app.services.policy_index import PolicyIndexingService, RetrievalService
from app.services.policy_reader import PolicyReader
from app.services.preclaim_service import PreClaimDetails, PreClaimService
from app.services.report import AnalysisReport
from app.services.uploads import PDF_CONTENT_TYPE, ClaimUpload, UploadedFile, UploadLimits
from tests.fixtures.synthetic_pdfs import POLICY_A, claim_paper_pdf, policy_pdf
from tests.integration.db_helpers import run_alembic
from tests.integration.test_docling_parser import make_parser
from tests.unit.services.fakes import ScriptedAI
from tests.unit.services.harness import load_config

pytestmark = pytest.mark.integration

VALUES = {
    "POLICY_NUMBER": ["SYN-A-0001"],
    "PATIENT_NAME": ["Test Person Alpha"],
    "SUM_INSURED": ["INR 5,00,000"],
    "INITIAL_WAITING_PERIOD": ["30 days"],
    "SPECIFIC_ILLNESS_WAITING_PERIOD": ["24 months"],
}
DETAILS = PreClaimDetails(
    treatment="Appendix removal",
    planned_date=date(2026, 6, 15),
    estimated_cost=Decimal(100000),
    pre_existing_condition=False,
)


class Stack:
    def __init__(
        self, settings: Settings, engine: Engine, client: QdrantClient, collection: str, root: Path
    ) -> None:
        self.ai = ScriptedAI(values=VALUES)
        self.repository = SqlCaseRepository(sessionmaker(bind=engine, expire_on_commit=False))
        self.storage = LocalFileStorage(root)
        self.store = QdrantStore(
            client, collection, index_version(settings), settings.retrieval_prefetch_limit
        )
        parser = make_parser(settings)
        dense = BgeEmbedder(
            settings.dense_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        )
        sparse = Bm25Embedder(
            settings.sparse_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        )
        self.indexing = PolicyIndexingService(parser, dense, sparse, self.store, self.storage)
        threshold = settings.quote_match_threshold
        extractor = FieldExtractor(
            self.ai,
            ExtractionSettings(threshold, settings.date_day_first, settings.extraction_max_chars),
        )
        config = load_config()
        thresholds = MatchingThresholds(
            settings.name_match_likely_same_threshold, settings.text_match_likely_same_threshold
        )
        toolkit = AnalysisToolkit(
            config=config,
            rules=YamlRuleRepository(settings.rules_dir).load(),
            engine=RulesEngine(default_checks(thresholds)),
            thresholds=thresholds,
            extractor=extractor,
            policy_reader=PolicyReader(
                extractor,
                RetrievalService(dense, sparse, self.store, settings.retrieval_top_k),
                ClauseChecker(self.ai, threshold),
                config,
            ),
            explainer=Explainer(
                self.ai,
                threshold,
                settings.max_explained_findings,
                config.explanations_never_say,
            ),
        )
        workflow = CaseWorkflow(
            repository=self.repository,
            storage=self.storage,
            parser=parser,
            indexing=self.indexing,
            limits=UploadLimits(settings.upload_max_file_bytes, settings.upload_max_files),
            clock=lambda: datetime.now(UTC),
        )
        self.preclaim = PreClaimService(workflow, toolkit)
        self.cases = CaseService(
            repository=self.repository,
            storage=self.storage,
            indexing=self.indexing,
            clock=lambda: datetime.now(UTC),
            list_limit=settings.cases_list_limit,
        )


@pytest.fixture
def stack(
    live_settings: Settings,
    scratch_engine: Engine,
    qdrant_client: QdrantClient,
    scratch_collection: str,
    tmp_path: Path,
) -> Stack:
    run_alembic(scratch_engine, "upgrade")
    return Stack(live_settings, scratch_engine, qdrant_client, scratch_collection, tmp_path)


def _uploads(policy: bytes) -> AnalysisUploads:
    claim_form = claim_paper_pdf(
        "Claim form (synthetic)",
        ("Patient name: Test Person Alpha", "Policy number: SYN-A-0001"),
    )
    return AnalysisUploads(
        policy=UploadedFile("policy.pdf", PDF_CONTENT_TYPE, policy),
        policy_id=None,
        documents=(
            ClaimUpload(
                UploadedFile("claim.pdf", PDF_CONTENT_TYPE, claim_form), DocumentType.CLAIM_FORM
            ),
        ),
    )


def test_preclaim_end_to_end_then_delete(stack: Stack, scratch_engine: Engine) -> None:
    # Generated once: reportlab stamps each new PDF, so a second render is a different file.
    policy = policy_pdf(POLICY_A)
    case = stack.preclaim.analyse(None, _uploads(policy), DETAILS)

    assert case.status is CaseStatus.ANALYSED
    # The synthetic policy states no policy period: the system abstains instead of guessing.
    assert case.result is Likelihood.CANNOT_ESTIMATE
    stored = stack.repository.get(case.id)
    assert stored is not None
    assert stored.report is not None
    report = AnalysisReport.model_validate(stored.report)
    sum_insured = next(f for f in report.findings if f.finding_type is FindingType.SUM_INSURED)
    assert sum_insured.sources[0].page == 1  # the schedule page of the synthetic policy
    names = next(r for r in report.consistency if r.field.value == "POLICY_NUMBER")
    assert names.status.value == "CONSISTENT"

    with scratch_engine.connect() as connection:

        def count(model: type) -> int:
            return int(connection.execute(select(func.count()).select_from(model)).scalar() or 0)

        assert count(FindingRecord) == len(report.findings)
        assert count(ExtractedFieldRecord) >= 1
        actions = connection.execute(select(AuditLogRecord.action)).scalars().all()
    assert sorted(actions) == ["ANALYSIS_COMPLETED", "CASE_CREATED", "POLICY_INDEXED"]

    policy_id = case.policy_id
    assert policy_id is not None
    assert stack.store.has_policy(policy_id)
    again = stack.preclaim.analyse(None, _uploads(policy), DETAILS)
    assert again.result is case.result
    assert again.policy_id == policy_id

    stack.cases.delete(case.id)
    assert stack.store.has_policy(policy_id)  # the second case still uses it
    stack.cases.delete(again.id)
    assert not stack.store.has_policy(policy_id)
    assert stack.repository.get(case.id) is None
