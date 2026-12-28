"""Builds the real services on in-memory fakes, with a synthetic policy and claim papers.

Every name, number and date below is invented for testing (not a regulatory or market value).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final

from app.core.settings import PROJECT_ROOT
from app.domain.analysis_config import AnalysisConfig
from app.domain.enums import DocumentType
from app.domain.rules.engine import RulesEngine, default_checks
from app.infrastructure.config.yaml_analysis_config import YamlAnalysisConfigLoader
from app.services.analysis_common import AnalysisToolkit
from app.services.case_service import CaseService
from app.services.case_workflow import AnalysisUploads, CaseWorkflow
from app.services.chat_answering import ChatLimits
from app.services.chat_service import ChatService
from app.services.clause_check import ClauseChecker
from app.services.explainer import Explainer
from app.services.field_extraction import ExtractionSettings, FieldExtractor
from app.services.grievance import GrievanceDrafter
from app.services.letter_audit import AccidentReader, LetterAuditor, LetterReader
from app.services.policy_index import PolicyIndexingService, RetrievalService
from app.services.policy_reader import PolicyReader
from app.services.postclaim_service import LetterTools, PostClaimService
from app.services.preclaim_service import PreClaimService
from app.services.uploads import PDF_CONTENT_TYPE, ClaimUpload, UploadedFile, UploadLimits
from tests.unit.domain.builders import THRESHOLDS, make_rule_set
from tests.unit.services.fakes import (
    FakeDenseEmbedder,
    FakeParser,
    FakeSparseEmbedder,
    FakeVectorStore,
    MemoryCaseRepository,
    MemoryChatRepository,
    MemoryStorage,
    ScriptedAI,
)
from tests.unit.services.plan_fakes import PlanHarness

QUOTE_THRESHOLD: Final = 90.0
TOP_K: Final = 5
CHAT_LIMITS: Final = ChatLimits(question_max_chars=200, context_messages=2, list_limit=3)
LIMITS: Final = UploadLimits(max_file_bytes=10_000, max_files=6)
NOW: Final = datetime(2024, 6, 1, 9, 0, tzinfo=UTC)
ANALYSIS_CONFIG_FILE: Final = PROJECT_ROOT / "config" / "analysis.yaml"

SPECIFIC_ILLNESS_CLAUSE: Final = (
    "Specific illness waiting period: 24 months of continuous cover for Cataract surgery "
    "and Hernia repair."
)


def policy_pages(cover_since: str = "01/04/2021") -> tuple[str, ...]:
    return (
        "Policy Schedule. Policy number: SYN-A-0001. Insured person: Test Person Alpha.\n\n"
        f"Policy period: from 01/04/2024 to 31/03/2025. Continuous cover since: {cover_since}.\n\n"
        "Sum insured: INR 5,00,000.",
        "Initial waiting period: claims in the first 30 days are not payable, except claims "
        "arising from an accident.\n\n"
        f"{SPECIFIC_ILLNESS_CLAUSE}\n\n"
        "Pre-existing disease waiting period: 36 months of continuous cover.",
        "Exclusions: we will not pay for Hair transplant procedures.\n\n"
        "Room rent: payable up to INR 5,000 per day.\n\n"
        "Co-payment: 10% of every admissible claim.",
    )


POLICY_VALUES: Final = {
    "POLICY_NUMBER": ["SYN-A-0001"],
    "PATIENT_NAME": ["Test Person Alpha"],
    "POLICY_START_DATE": ["01/04/2024"],
    "POLICY_END_DATE": ["31/03/2025"],
    "CONTINUOUS_COVER_SINCE": ["01/04/2021", "01/04/2024"],
    "SUM_INSURED": ["INR 5,00,000"],
    "INITIAL_WAITING_PERIOD": ["30 days"],
    "SPECIFIC_ILLNESS_WAITING_PERIOD": ["24 months"],
    "PRE_EXISTING_DISEASE_WAITING_PERIOD": ["36 months"],
    "ROOM_RENT_LIMIT_PER_DAY": ["INR 5,000"],
    "CO_PAYMENT_PERCENT": ["10%"],
}


def pdf(name: str) -> bytes:
    return f"%PDF-1.4 synthetic {name}".encode()


def upload(data: bytes, file_name: str = "file.pdf") -> UploadedFile:
    return UploadedFile(file_name, PDF_CONTENT_TYPE, data)


def load_config() -> AnalysisConfig:
    return YamlAnalysisConfigLoader(ANALYSIS_CONFIG_FILE).load()


@dataclass
class Harness:
    ai: ScriptedAI = field(default_factory=lambda: ScriptedAI(values=dict(POLICY_VALUES)))
    parser: FakeParser = field(default_factory=FakeParser)
    store: FakeVectorStore = field(default_factory=FakeVectorStore)
    storage: MemoryStorage = field(default_factory=MemoryStorage)
    repository: MemoryCaseRepository = field(default_factory=MemoryCaseRepository)
    config: AnalysisConfig = field(default_factory=load_config)
    plans: PlanHarness = field(default_factory=PlanHarness)

    def __post_init__(self) -> None:
        self.dense, self.sparse = FakeDenseEmbedder(), FakeSparseEmbedder()
        self.messages = MemoryChatRepository(self.repository)

    # ------------------------------------------------------------ inputs

    def policy(self, cover_since: str = "01/04/2021") -> UploadedFile:
        data = self.parser.register(pdf(f"policy {cover_since}"), *policy_pages(cover_since))
        return upload(data, "policy.pdf")

    def document(self, doc_type: DocumentType, *pages: str) -> ClaimUpload:
        data = self.parser.register(pdf(f"{doc_type.value} {len(self.parser.documents)}"), *pages)
        return ClaimUpload(upload(data, f"{doc_type.value.lower()}.pdf"), doc_type)

    def uploads(self, policy: UploadedFile, *documents: ClaimUpload) -> AnalysisUploads:
        return AnalysisUploads(policy=policy, policy_id=None, documents=tuple(documents))

    # ------------------------------------------------------------ services

    def indexing(self) -> PolicyIndexingService:
        return PolicyIndexingService(self.parser, self.dense, self.sparse, self.store, self.storage)

    def workflow(self) -> CaseWorkflow:
        return CaseWorkflow(
            repository=self.repository,
            storage=self.storage,
            parser=self.parser,
            indexing=self.indexing(),
            limits=LIMITS,
            clock=lambda: NOW,
        )

    def retrieval(self) -> RetrievalService:
        return RetrievalService(self.dense, self.sparse, self.store, TOP_K)

    def toolkit(self) -> AnalysisToolkit:
        extractor = FieldExtractor(
            self.ai, ExtractionSettings(QUOTE_THRESHOLD, day_first=True, max_chars=20_000)
        )
        return AnalysisToolkit(
            config=self.config,
            rules=make_rule_set(),
            engine=RulesEngine(default_checks(THRESHOLDS)),
            thresholds=THRESHOLDS,
            extractor=extractor,
            policy_reader=PolicyReader(
                extractor, self.retrieval(), ClauseChecker(self.ai, QUOTE_THRESHOLD), self.config
            ),
            explainer=Explainer(self.ai, QUOTE_THRESHOLD, 3, self.config.explanations_never_say),
        )

    def preclaim(self) -> PreClaimService:
        return PreClaimService(self.workflow(), self.toolkit())

    def postclaim(self) -> PostClaimService:
        checker = ClauseChecker(self.ai, QUOTE_THRESHOLD)
        letter = LetterTools(
            reader=LetterReader(self.ai, QUOTE_THRESHOLD, max_chars=20_000),
            accidents=AccidentReader(checker, self.config, max_chars=20_000),
            auditor=LetterAuditor(self.retrieval(), checker, self.config),
            drafter=GrievanceDrafter(self.ai),
        )
        return PostClaimService(self.workflow(), self.toolkit(), letter)

    def chat(self) -> ChatService:
        return ChatService(
            cases=self.repository,
            messages=self.messages,
            retrieval=self.retrieval(),
            plans=self.plans.evidence(),
            answerer=self.plans.answerer(lambda: self.ai),
            advisor=self.plans.advisor(lambda: self.ai),
            limits=CHAT_LIMITS,
            clock=lambda: NOW,
        )

    def cases(self) -> CaseService:
        return CaseService(
            repository=self.repository,
            storage=self.storage,
            indexing=self.indexing(),
            clock=lambda: NOW,
            list_limit=10,
        )
