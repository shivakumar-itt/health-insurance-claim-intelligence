"""The local FastEmbed models (downloaded to EMBEDDING_CACHE_DIR on first run)."""

from __future__ import annotations

import math

import pytest

from app.core.settings import Settings
from app.domain.ports import DenseVector
from app.infrastructure.embeddings.bge_embedder import BgeEmbedder
from app.infrastructure.embeddings.bm25_embedder import Bm25Embedder

pytestmark = pytest.mark.integration

BGE_SMALL_DIMENSIONS = 384  # published size of BAAI/bge-small-en-v1.5
CATARACT_PASSAGE = "Cataract surgery is payable after 24 months of continuous cover."
ROOM_PASSAGE = "Room rent is payable up to the limit stated in the schedule per day."


@pytest.fixture(scope="module")
def dense(live_settings: Settings) -> BgeEmbedder:
    return BgeEmbedder(
        live_settings.dense_embedding_model,
        live_settings.embedding_cache_dir,
        live_settings.embedding_batch_size,
    )


@pytest.fixture(scope="module")
def sparse(live_settings: Settings) -> Bm25Embedder:
    return Bm25Embedder(
        live_settings.sparse_embedding_model,
        live_settings.embedding_cache_dir,
        live_settings.embedding_batch_size,
    )


def _cosine(a: DenseVector, b: DenseVector) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.hypot(*a) * math.hypot(*b))


def test_dense_vectors_have_model_size_and_are_deterministic(dense: BgeEmbedder) -> None:
    first = dense.embed_documents([CATARACT_PASSAGE])
    again = dense.embed_documents([CATARACT_PASSAGE])
    assert len(first[0]) == BGE_SMALL_DIMENSIONS
    assert first == again
    assert dense.embed_documents([]) == []


def test_dense_query_is_closest_to_the_relevant_passage(dense: BgeEmbedder) -> None:
    cataract, room = dense.embed_documents([CATARACT_PASSAGE, ROOM_PASSAGE])
    query = dense.embed_query("When is cataract treatment covered?")
    assert _cosine(query, cataract) > _cosine(query, room)


def test_token_counts_include_special_tokens(dense: BgeEmbedder) -> None:
    (count,) = dense.token_counts(["cataract"])
    assert count >= 3  # [CLS] + at least one word piece + [SEP]


def test_bm25_vectors_share_terms_between_query_and_passage(sparse: Bm25Embedder) -> None:
    (passage,) = sparse.embed_documents([CATARACT_PASSAGE])
    query = sparse.embed_query("cataract waiting period")
    assert passage.indices
    assert len(passage.indices) == len(passage.values)
    assert set(query.indices) & set(passage.indices)
    assert sparse.embed_documents([]) == []
