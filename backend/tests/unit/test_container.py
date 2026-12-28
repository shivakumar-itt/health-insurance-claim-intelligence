"""The composition root wires every adapter without network I/O or model loading."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pydantic import SecretStr

from app.container import Container, build_container, close_container, index_version
from app.core.errors import ConfigurationError
from app.core.settings import AIProvider, Settings
from app.domain.ports import (
    AIService,
    CaseRepository,
    ChatRepository,
    DenseEmbedder,
    DocumentParser,
    FileStorage,
    PlanRepository,
    RuleRepository,
    SparseEmbedder,
    VectorStore,
)
from app.infrastructure.ai.fallback_service import FallbackAIService
from app.infrastructure.ai.prompted_ai_service import PromptedAIService


@pytest.fixture
def container(settings: Settings) -> Iterator[Container]:
    built = build_container(settings)
    try:
        yield built
    finally:
        close_container(built)


def test_adapters_satisfy_their_ports(container: Container) -> None:
    # Assignments are checked by mypy; the asserts document the wiring.
    parser: DocumentParser = container.document_parser
    dense: DenseEmbedder = container.dense_embedder
    sparse: SparseEmbedder = container.sparse_embedder
    store: VectorStore = container.vector_store
    files: FileStorage = container.file_storage
    cases: CaseRepository = container.case_repository
    chat: ChatRepository = container.chat_repository
    plans: PlanRepository = container.plan_repository
    rules: RuleRepository = container.rule_repository
    assert all(
        a is not None for a in (parser, dense, sparse, store, files, cases, chat, plans, rules)
    )


def test_ai_service_needs_provider_settings(settings: Settings) -> None:
    unconfigured = settings.model_copy(
        update={
            "ai_provider": AIProvider.OPENROUTER,
            "openrouter_api_key": None,
            "openrouter_model": None,
        }
    )
    built = build_container(unconfigured)
    try:
        with pytest.raises(ConfigurationError, match="OPENROUTER_API_KEY"):
            built.ai_service()
        built.chat_service()  # the chat history must load without a provider
    finally:
        close_container(built)


def test_ai_service_is_built_when_configured(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "ai_provider": AIProvider.OPENROUTER,
            "openrouter_api_key": SecretStr("synthetic-key"),
            "openrouter_model": "v/m",
        }
    )
    built = build_container(configured)
    try:
        service: AIService = built.ai_service()
        assert isinstance(service, PromptedAIService)
    finally:
        close_container(built)


@pytest.mark.parametrize(
    ("chat_provider", "chat_uses"), [(AIProvider.OPENROUTER, "OPENROUTER"), (None, "GROQ")]
)
def test_the_chatbot_can_have_its_own_provider(
    settings: Settings, chat_provider: AIProvider | None, chat_uses: str
) -> None:
    built = build_container(
        settings.model_copy(
            update={
                "ai_provider": AIProvider.GROQ,
                "chat_ai_provider": chat_provider,
                "groq_api_key": None,
                "openrouter_api_key": None,
            }
        )
    )
    try:
        with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
            built.ai_service()
        with pytest.raises(ConfigurationError, match=f"{chat_uses}_API_KEY"):
            built.chat_ai_service()
    finally:
        close_container(built)


def test_only_the_groq_chatbot_has_models_of_its_own(settings: Settings) -> None:
    groq = {
        "ai_provider": AIProvider.GROQ,
        "chat_ai_provider": None,
        "groq_api_key": SecretStr("test"),
        "groq_model": "test/first",
        "groq_chat_models": ["test/chat", "test/backup"],
    }
    built = build_container(settings.model_copy(update=groq))
    try:
        assert isinstance(built.chat_ai_service(), FallbackAIService)
        assert not isinstance(built.ai_service(), FallbackAIService)
    finally:
        close_container(built)


def test_index_version_changes_with_models_and_chunk_size(settings: Settings) -> None:
    base = index_version(settings)
    assert settings.dense_embedding_model in base
    for change in (
        {"dense_embedding_model": "other/dense"},
        {"sparse_embedding_model": "other/sparse"},
        {"chunk_max_tokens": settings.chunk_max_tokens + 1},
    ):
        assert index_version(settings.model_copy(update=change)) != base
