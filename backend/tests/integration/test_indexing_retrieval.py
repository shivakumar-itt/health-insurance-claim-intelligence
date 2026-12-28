"""Docling -> embeddings -> Qdrant -> hybrid search, with the real adapters and synthetic PDFs.

The glue below (chunk ids, pairing vectors) is the minimum needed to exercise the adapters
together; the production version is the Phase 4 indexing and retrieval services.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator

import pytest
from qdrant_client import QdrantClient

from app.container import index_version
from app.core.settings import Settings
from app.domain.ports import IndexedChunk, PolicyChunk, RetrievedChunk
from app.infrastructure.embeddings.bge_embedder import BgeEmbedder
from app.infrastructure.embeddings.bm25_embedder import Bm25Embedder
from app.infrastructure.parsing.docling_parser import DoclingParser
from app.infrastructure.vector.qdrant_store import QdrantStore
from tests.fixtures.synthetic_pdfs import (
    EXCLUSIONS_PAGE,
    POLICY_A,
    POLICY_B,
    WAITING_PERIOD_PAGE,
    SyntheticPolicy,
    policy_pdf,
)
from tests.integration.test_docling_parser import make_parser

pytestmark = pytest.mark.integration

TOP_K = 3


class Pipeline:
    def __init__(self, settings: Settings, store: QdrantStore) -> None:
        self.parser: DoclingParser = make_parser(settings)
        self.dense = BgeEmbedder(
            settings.dense_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        )
        self.sparse = Bm25Embedder(
            settings.sparse_embedding_model,
            settings.embedding_cache_dir,
            settings.embedding_batch_size,
        )
        self.store = store

    def index(self, policy: SyntheticPolicy) -> str:
        data = policy_pdf(policy)
        policy_id = hashlib.sha256(data).hexdigest()
        parsed = self.parser.parse(data, "synthetic.pdf")
        texts = [chunk.text for chunk in parsed.chunks]
        dense, sparse = self.dense.embed_documents(texts), self.sparse.embed_documents(texts)
        items = [
            IndexedChunk(
                chunk=PolicyChunk(policy_id, f"{n:04d}", chunk.page, chunk.section, chunk.text),
                dense=d,
                sparse=s,
            )
            for n, (chunk, d, s) in enumerate(zip(parsed.chunks, dense, sparse, strict=True))
        ]
        self.store.replace_policy(policy_id, items)
        return policy_id

    def ask(self, policy_id: str, question: str) -> list[RetrievedChunk]:
        return self.store.search(
            policy_id, self.dense.embed_query(question), self.sparse.embed_query(question), TOP_K
        )


@pytest.fixture(scope="module")
def indexed(
    live_settings: Settings, qdrant_client: QdrantClient
) -> Iterator[tuple[Pipeline, str, str]]:
    collection = f"scratch_test_{uuid.uuid4().hex[:12]}"
    store = QdrantStore(
        qdrant_client,
        collection,
        index_version(live_settings),
        live_settings.retrieval_prefetch_limit,
    )
    pipeline = Pipeline(live_settings, store)
    try:
        yield pipeline, pipeline.index(POLICY_A), pipeline.index(POLICY_B)
    finally:
        if qdrant_client.collection_exists(collection):
            qdrant_client.delete_collection(collection)


def test_question_finds_the_clause_on_the_right_page(indexed: tuple[Pipeline, str, str]) -> None:
    pipeline, policy_a, _ = indexed
    results = pipeline.ask(policy_a, "How long is the waiting period for cataract surgery?")
    assert results[0].chunk.page == WAITING_PERIOD_PAGE
    assert POLICY_A.specific_illness in " ".join(r.chunk.text for r in results)


def test_exclusion_question_finds_the_exclusions_page(indexed: tuple[Pipeline, str, str]) -> None:
    pipeline, policy_a, _ = indexed
    results = pipeline.ask(policy_a, "Is a hair transplant excluded?")
    assert results[0].chunk.page == EXCLUSIONS_PAGE


def test_retrieval_is_restricted_to_the_case_policy(indexed: tuple[Pipeline, str, str]) -> None:
    pipeline, policy_a, policy_b = indexed
    # Ask policy A about a term that exists only in policy B.
    results = pipeline.ask(policy_a, f"Is {POLICY_B.unique_exclusion.lower()} covered?")
    assert results
    assert {r.chunk.policy_id for r in results} == {policy_a}
    assert all(POLICY_B.unique_exclusion not in r.chunk.text for r in results)
    assert {r.chunk.policy_id for r in pipeline.ask(policy_b, "cataract")} == {policy_b}


def test_indexed_policy_is_reused_not_reprocessed(indexed: tuple[Pipeline, str, str]) -> None:
    pipeline, policy_a, _ = indexed
    assert pipeline.store.has_policy(policy_a)
