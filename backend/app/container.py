"""Composition root: the only place where concrete adapters are constructed and wired.

The container is built in the FastAPI lifespan (never at import time), stored on
``app.state`` and handed to route handlers through the ``get_*`` providers below,
which are used with ``Depends``. Services receive ports, never concrete classes.

Construction does no network I/O and loads no models: the embedding models load on first use,
Docling in the background once the app has started (``preload_document_parser``) or on first use,
and the AI service is built on demand so the API starts (and reports health) before a language-
model key is configured. The regulatory rules and the analysis config are loaded and validated
here, so a broken rule or config file stops the app at startup.

Analysis services are built per request (they hold the AI service, which is built per use).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import Annotated, Final

import httpx
from fastapi import Depends, Request
from qdrant_client import QdrantClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import ConfigurationError
from app.core.settings import AIProvider, Settings
from app.domain.analysis_config import AnalysisConfig
from app.domain.entities import RuleSet
from app.domain.plan_config import PlanSettings
from app.domain.ports import AIService, DocumentParser
from app.domain.rules.cross_document import MatchingThresholds
from app.domain.rules.engine import RulesEngine, default_checks
from app.infrastructure.ai.chat_completions import ChatCompletionsClient, ChatEndpoint, ChatOptions
from app.infrastructure.ai.fallback_service import FallbackAIService
from app.infrastructure.ai.groq_service import groq_endpoint
from app.infrastructure.ai.huggingface_service import huggingface_endpoint
from app.infrastructure.ai.openrouter_service import openrouter_endpoint
from app.infrastructure.ai.prompt_loader import PromptLoader
from app.infrastructure.ai.prompted_ai_service import PromptedAIService
from app.infrastructure.ai.response_cache import FileResponseCache
from app.infrastructure.config.yaml_analysis_config import YamlAnalysisConfigLoader
from app.infrastructure.config.yaml_plan_config import YamlPlanConfigLoader
from app.infrastructure.db.chat_repository import SqlChatRepository
from app.infrastructure.db.plan_repository import SqlPlanRepository
from app.infrastructure.db.repositories import SqlCaseRepository
from app.infrastructure.db.session import DatabaseProbe, create_db_engine, create_session_factory
from app.infrastructure.embeddings.bge_embedder import BgeEmbedder
from app.infrastructure.embeddings.bm25_embedder import Bm25Embedder
from app.infrastructure.parsing.docling_parser import DoclingOptions, DoclingParser
from app.infrastructure.parsing.page_passages import PagePassageParser
from app.infrastructure.parsing.pdf_page_text import PdfPageText
from app.infrastructure.rules.yaml_rule_repository import YamlRuleRepository
from app.infrastructure.storage.local_file_storage import LocalFileStorage
from app.infrastructure.vector.qdrant_store import QdrantProbe, QdrantStore
from app.infrastructure.web.plan_downloader import DownloadLimits, PlanDownloader
from app.services.analysis_common import AnalysisToolkit
from app.services.case_service import CaseService
from app.services.case_workflow import CaseWorkflow
from app.services.chat_answering import ChatAnswerer, ChatLimits
from app.services.chat_service import ChatService
from app.services.clause_check import ClauseChecker
from app.services.consistency_service import ConsistencyService
from app.services.explainer import Explainer
from app.services.field_extraction import ExtractionSettings, FieldExtractor
from app.services.grievance import GrievanceDrafter
from app.services.health_service import HealthService
from app.services.letter_audit import AccidentReader, LetterAuditor, LetterReader
from app.services.plan_advice import PlanAdvisor
from app.services.plan_catalogue import PlanCatalogueService
from app.services.plan_chat import PlanChatService
from app.services.plan_evidence import PlanEvidenceService
from app.services.plan_index import PlanDocumentIndex
from app.services.plan_names import PlanRecogniser
from app.services.plan_reader import PlanDetailReader
from app.services.plan_refresh import PlanRefreshService
from app.services.policy_index import PolicyIndexingService, RetrievalService
from app.services.policy_reader import PolicyReader
from app.services.postclaim_service import LetterTools, PostClaimService
from app.services.preclaim_service import PreClaimService
from app.services.uploads import UploadLimits

ENDPOINT_BY_PROVIDER: Final[Mapping[AIProvider, Callable[[Settings], ChatEndpoint]]] = (
    MappingProxyType(
        {
            AIProvider.OPENROUTER: openrouter_endpoint,
            AIProvider.HUGGINGFACE: huggingface_endpoint,
            AIProvider.GROQ: groq_endpoint,
        }
    )
)
INDEX_VERSION_SEPARATOR: Final = "|"

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


def index_version(settings: Settings) -> str:
    """What the stored vectors depend on; changing any part makes policies be indexed again."""
    return INDEX_VERSION_SEPARATOR.join(
        (
            settings.dense_embedding_model,
            settings.sparse_embedding_model,
            str(settings.chunk_max_tokens),
        )
    )


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    engine: Engine
    session_factory: sessionmaker[Session]
    http_client: httpx.Client
    qdrant_client: QdrantClient
    prompt_loader: PromptLoader
    document_parser: DoclingParser
    dense_embedder: BgeEmbedder
    sparse_embedder: Bm25Embedder
    vector_store: QdrantStore
    file_storage: LocalFileStorage
    case_repository: SqlCaseRepository
    chat_repository: SqlChatRepository
    plan_repository: SqlPlanRepository
    rule_repository: YamlRuleRepository
    rules: RuleSet
    analysis_config: AnalysisConfig
    plan_settings: PlanSettings

    def preload_document_parser(self) -> None:
        """Load the document parser in the background: the app answers meanwhile. If it fails, the
        first analysis tries again and reports the error."""

        def load() -> None:
            try:
                self.document_parser.preload()
            except Exception:
                logger.exception("Document parser could not be loaded at start")

        threading.Thread(target=load, name="document-parser-preload", daemon=True).start()

    def health_service(self) -> HealthService:
        return HealthService(probes=[DatabaseProbe(self.engine), QdrantProbe(self.qdrant_client)])

    def ai_service(self) -> AIService:
        """Built per use from settings; raises ConfigurationError if the provider is not set up."""
        return self._ai_service(self.settings.ai_provider)

    def chat_ai_service(self) -> AIService:
        """The chatbot's requests are larger, so it may use a provider of its own. Someone is
        waiting for the answer: at Groq, the next model takes over at once when one is at its limit.
        """
        provider = self.settings.chat_ai_provider or self.settings.ai_provider
        models = self.settings.groq_chat_models if provider is AIProvider.GROQ else []
        if not models:
            return self._ai_service(provider)
        *earlier, last = models
        return FallbackAIService(
            [
                *(self._ai_service(provider, model=m, max_retries=0) for m in earlier),
                self._ai_service(provider, model=last),
            ]
        )

    def _ai_service(
        self, provider: AIProvider, *, model: str | None = None, max_retries: int | None = None
    ) -> AIService:
        settings = self.settings
        endpoint = ENDPOINT_BY_PROVIDER[provider](settings)
        client = ChatCompletionsClient(
            endpoint=endpoint if model is None else replace(endpoint, model=model),
            options=ChatOptions(
                temperature=settings.ai_temperature,
                max_output_tokens=settings.ai_max_output_tokens,
                timeout_seconds=settings.ai_timeout_seconds,
                max_retries=settings.ai_max_retries if max_retries is None else max_retries,
                retry_backoff_seconds=settings.ai_retry_backoff_seconds,
                request_json_mode=settings.ai_request_json_mode,
            ),
            http_client=self.http_client,
        )
        cache = FileResponseCache(settings.ai_cache_dir) if settings.ai_cache_enabled else None
        return PromptedAIService(prompts=self.prompt_loader, client=client, cache=cache)

    # ------------------------------------------------------------ services

    @property
    def upload_limits(self) -> UploadLimits:
        return UploadLimits(self.settings.upload_max_file_bytes, self.settings.upload_max_files)

    def indexing_service(self, parser: DocumentParser | None = None) -> PolicyIndexingService:
        return PolicyIndexingService(
            parser or self.document_parser,
            self.dense_embedder,
            self.sparse_embedder,
            self.vector_store,
            self.file_storage,
        )

    def retrieval_service(self) -> RetrievalService:
        return RetrievalService(
            self.dense_embedder,
            self.sparse_embedder,
            self.vector_store,
            self.settings.retrieval_top_k,
        )

    def case_service(self) -> CaseService:
        return CaseService(
            repository=self.case_repository,
            storage=self.file_storage,
            indexing=self.indexing_service(),
            clock=utc_now,
            list_limit=self.settings.cases_list_limit,
        )

    def case_workflow(self) -> CaseWorkflow:
        return CaseWorkflow(
            repository=self.case_repository,
            storage=self.file_storage,
            parser=self.document_parser,
            indexing=self.indexing_service(),
            limits=self.upload_limits,
            clock=utc_now,
        )

    def analysis_toolkit(self, ai: AIService) -> AnalysisToolkit:
        settings = self.settings
        threshold = settings.quote_match_threshold
        extractor = FieldExtractor(
            ai,
            ExtractionSettings(
                quote_threshold=threshold,
                day_first=settings.date_day_first,
                max_chars=settings.extraction_max_chars,
            ),
        )
        thresholds = MatchingThresholds(
            name_likely_same=settings.name_match_likely_same_threshold,
            text_likely_same=settings.text_match_likely_same_threshold,
        )
        return AnalysisToolkit(
            config=self.analysis_config,
            rules=self.rules,
            engine=RulesEngine(default_checks(thresholds)),
            thresholds=thresholds,
            extractor=extractor,
            policy_reader=PolicyReader(
                extractor,
                self.retrieval_service(),
                ClauseChecker(ai, threshold),
                self.analysis_config,
            ),
            explainer=Explainer(
                ai,
                threshold,
                settings.max_explained_findings,
                self.analysis_config.explanations_never_say,
            ),
        )

    def preclaim_service(self) -> PreClaimService:
        return PreClaimService(self.case_workflow(), self.analysis_toolkit(self.ai_service()))

    def postclaim_service(self) -> PostClaimService:
        ai = self.ai_service()
        threshold = self.settings.quote_match_threshold
        max_chars = self.settings.extraction_max_chars
        checker = ClauseChecker(ai, threshold)
        letter = LetterTools(
            reader=LetterReader(ai, threshold, max_chars),
            accidents=AccidentReader(checker, self.analysis_config, max_chars),
            auditor=LetterAuditor(self.retrieval_service(), checker, self.analysis_config),
            drafter=GrievanceDrafter(ai),
        )
        return PostClaimService(self.case_workflow(), self.analysis_toolkit(ai), letter)

    def consistency_service(self) -> ConsistencyService:
        return ConsistencyService(
            self.document_parser, self.analysis_toolkit(self.ai_service()), self.upload_limits
        )

    @property
    def chat_limits(self) -> ChatLimits:
        return ChatLimits(
            question_max_chars=self.settings.chat_question_max_chars,
            context_messages=self.settings.chat_context_messages,
            list_limit=self.settings.chat_list_limit,
        )

    def chat_answerer(self) -> ChatAnswerer:
        return ChatAnswerer(
            self.chat_ai_service,
            self.settings.quote_match_threshold,
            PlanRecogniser(self.plan_settings),
        )

    def plan_evidence_service(self) -> PlanEvidenceService:
        return PlanEvidenceService(
            self.plan_settings,
            self.plan_catalogue_service(),
            self.plan_document_index(),
            PlanRecogniser(self.plan_settings),
        )

    def plan_advisor(self) -> PlanAdvisor:
        return PlanAdvisor(self.plan_settings, self.plan_catalogue_service(), self.chat_ai_service)

    def plan_chat_service(self) -> PlanChatService:
        return PlanChatService(
            messages=self.chat_repository,
            evidence=self.plan_evidence_service(),
            answerer=self.chat_answerer(),
            advisor=self.plan_advisor(),
            limits=self.chat_limits,
            keep_unused=timedelta(days=self.settings.chat_conversation_keep_days),
            clock=utc_now,
        )

    def chat_service(self) -> ChatService:
        return ChatService(
            cases=self.case_repository,
            messages=self.chat_repository,
            retrieval=self.retrieval_service(),
            plans=self.plan_evidence_service(),
            answerer=self.chat_answerer(),
            advisor=self.plan_advisor(),
            limits=self.chat_limits,
            clock=utc_now,
        )

    def plan_document_index(self) -> PlanDocumentIndex:
        parser = PagePassageParser(
            PdfPageText(), self.settings.dense_embedding_model, self.settings.chunk_max_tokens
        )
        return PlanDocumentIndex(
            self.indexing_service(parser),
            self.retrieval_service(),
            self.vector_store,
            self.file_storage,
        )

    def plan_catalogue_service(self) -> PlanCatalogueService:
        return PlanCatalogueService(self.plan_settings, self.plan_repository, utc_now)

    def plan_refresh_service(self) -> PlanRefreshService:
        settings, plans = self.settings, self.plan_settings
        return PlanRefreshService(
            settings=plans,
            downloader=PlanDownloader(
                self.http_client,
                plans.allowed_hosts,
                DownloadLimits(
                    client_name=settings.plan_download_client_name,
                    timeout_seconds=settings.plan_download_timeout_seconds,
                    max_bytes=settings.plan_download_max_bytes,
                    max_redirects=settings.plan_download_max_redirects,
                ),
            ),
            page_reader=PdfPageText(),
            details=lambda: PlanDetailReader(
                self.ai_service(),
                quote_threshold=settings.quote_match_threshold,
                max_chars=settings.extraction_max_chars,
                blank_values=plans.blank_values,
            ),
            plans=self.plan_repository,
            storage=self.file_storage,
            index=self.plan_document_index(),
            clock=utc_now,
        )


def build_container(settings: Settings) -> Container:
    engine = create_db_engine(settings)
    session_factory = create_session_factory(engine)
    qdrant_client = QdrantClient(
        url=str(settings.qdrant_url),
        api_key=(
            None if settings.qdrant_api_key is None else settings.qdrant_api_key.get_secret_value()
        ),
        timeout=settings.qdrant_timeout_seconds,
        # The client otherwise calls the server while being constructed; versions are checked by
        # the integration tests instead (see tests/integration/test_qdrant_store.py).
        check_compatibility=False,
    )
    rule_repository = YamlRuleRepository(settings.rules_dir)
    return Container(
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        http_client=httpx.Client(),
        qdrant_client=qdrant_client,
        prompt_loader=PromptLoader(settings.prompts_dir),
        document_parser=DoclingParser(
            DoclingOptions(
                ocr_enabled=settings.docling_ocr_enabled,
                table_structure_enabled=settings.docling_table_structure_enabled,
                tokenizer_model=settings.dense_embedding_model,
                chunk_max_tokens=settings.chunk_max_tokens,
            )
        ),
        dense_embedder=BgeEmbedder(
            settings.dense_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        ),
        sparse_embedder=Bm25Embedder(
            settings.sparse_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        ),
        vector_store=QdrantStore(
            qdrant_client,
            collection=settings.qdrant_collection,
            index_version=index_version(settings),
            prefetch_limit=settings.retrieval_prefetch_limit,
        ),
        file_storage=LocalFileStorage(settings.storage_dir),
        case_repository=SqlCaseRepository(session_factory),
        chat_repository=SqlChatRepository(session_factory),
        plan_repository=SqlPlanRepository(session_factory),
        rule_repository=rule_repository,
        rules=rule_repository.load(),
        analysis_config=YamlAnalysisConfigLoader(settings.analysis_config_file).load(),
        plan_settings=YamlPlanConfigLoader(settings.plans_config_dir).load(),
    )


def close_container(container: Container) -> None:
    container.http_client.close()
    container.qdrant_client.close()
    container.engine.dispose()


# ---------------------------------------------------------------- FastAPI providers


def get_container(request: Request) -> Container:
    container = getattr(request.app.state, "container", None)
    if not isinstance(container, Container):
        msg = "Application container is not initialised; was the app started via create_app()?"
        raise ConfigurationError(msg)
    return container


ContainerDep = Annotated[Container, Depends(get_container)]


def get_settings(container: ContainerDep) -> Settings:
    return container.settings


def get_health_service(container: ContainerDep) -> HealthService:
    return container.health_service()


def get_case_service(container: ContainerDep) -> CaseService:
    return container.case_service()


def get_preclaim_service(container: ContainerDep) -> PreClaimService:
    return container.preclaim_service()


def get_postclaim_service(container: ContainerDep) -> PostClaimService:
    return container.postclaim_service()


def get_consistency_service(container: ContainerDep) -> ConsistencyService:
    return container.consistency_service()


def get_chat_service(container: ContainerDep) -> ChatService:
    return container.chat_service()


def get_plan_catalogue_service(container: ContainerDep) -> PlanCatalogueService:
    return container.plan_catalogue_service()


def get_plan_chat_service(container: ContainerDep) -> PlanChatService:
    return container.plan_chat_service()
