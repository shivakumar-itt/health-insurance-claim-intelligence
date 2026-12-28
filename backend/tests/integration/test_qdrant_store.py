"""QdrantStore against the real Qdrant container, with small synthetic vectors (no models)."""

from __future__ import annotations

import importlib.metadata

import pytest
from qdrant_client import QdrantClient
from qdrant_client.common.version_check import is_compatible

from app.core.errors import ConfigurationError
from app.core.settings import Settings
from app.domain.ports import IndexedChunk, PolicyChunk, SparseVector
from app.infrastructure.vector.qdrant_store import QdrantStore

pytestmark = pytest.mark.integration

POLICY_A = "a" * 64
POLICY_B = "b" * 64
VERSION = "test-models|512"
PREFETCH = 10

# Four-dimensional "embeddings": each axis stands for one topic.
CATARACT, ROOM_RENT, EXCLUSION, OTHER = (
    (1.0, 0, 0, 0),
    (0, 1.0, 0, 0),
    (0, 0, 1.0, 0),
    (0, 0, 0, 1.0),
)
TERM_CATARACT, TERM_ROOM, TERM_EXCLUSION = 11, 22, 33


def _item(policy_id: str, n: int, dense: tuple[float, ...], term: int) -> IndexedChunk:
    chunk = PolicyChunk(
        policy_id=policy_id,
        chunk_id=f"chunk-{n}",
        page=n,
        section=f"Section {n}",
        text=f"synthetic text {n} for {policy_id[:4]}",
    )
    return IndexedChunk(chunk=chunk, dense=dense, sparse=SparseVector((term,), (1.0,)))


def _policy(policy_id: str) -> list[IndexedChunk]:
    return [
        _item(policy_id, 1, CATARACT, TERM_CATARACT),
        _item(policy_id, 2, ROOM_RENT, TERM_ROOM),
        _item(policy_id, 3, EXCLUSION, TERM_EXCLUSION),
    ]


@pytest.fixture
def store(qdrant_client: QdrantClient, scratch_collection: str) -> QdrantStore:
    return QdrantStore(qdrant_client, scratch_collection, VERSION, prefetch_limit=PREFETCH)


def test_client_and_server_versions_are_compatible(
    qdrant_client: QdrantClient, live_settings: Settings
) -> None:
    server = qdrant_client.info().version
    client = importlib.metadata.version("qdrant-client")
    assert is_compatible(client, server), f"qdrant-client {client} vs server {server}"


def test_empty_store_has_nothing(store: QdrantStore) -> None:
    assert store.has_policy(POLICY_A) is False
    assert store.search(POLICY_A, CATARACT, SparseVector((TERM_CATARACT,), (1.0,)), 5) == []
    store.delete_policy(POLICY_A)  # no collection yet: a no-op, not an error


def test_indexed_policy_is_found_with_payload(store: QdrantStore) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    assert store.has_policy(POLICY_A)
    results = store.search(POLICY_A, CATARACT, SparseVector((TERM_CATARACT,), (1.0,)), 3)
    top = results[0].chunk
    assert (top.page, top.section, top.chunk_id) == (1, "Section 1", "chunk-1")
    assert top.policy_id == POLICY_A


def test_search_never_returns_another_policys_chunks(store: QdrantStore) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    store.replace_policy(POLICY_B, _policy(POLICY_B))
    results = store.search(POLICY_A, CATARACT, SparseVector((TERM_CATARACT,), (1.0,)), 10)
    assert len(results) == len(_policy(POLICY_A))
    assert {r.chunk.policy_id for r in results} == {POLICY_A}
    dense_only = store.search_dense(POLICY_B, CATARACT, 10)
    assert {r.chunk.policy_id for r in dense_only} == {POLICY_B}


def test_rrf_combines_dense_and_sparse_rankings(store: QdrantStore) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    # Dense points at room rent, BM25 at exclusions: both must be in the fused top two.
    results = store.search(POLICY_A, ROOM_RENT, SparseVector((TERM_EXCLUSION,), (1.0,)), 2)
    assert {r.chunk.page for r in results} == {2, 3}
    assert results[0].score >= results[1].score


def test_reindexing_replaces_instead_of_duplicating(
    store: QdrantStore, qdrant_client: QdrantClient, scratch_collection: str
) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    store.replace_policy(POLICY_A, _policy(POLICY_A)[:2])  # e.g. re-chunked: one chunk fewer
    assert qdrant_client.count(scratch_collection).count == 2


def test_policy_indexed_with_other_models_is_not_reused(
    store: QdrantStore, qdrant_client: QdrantClient, scratch_collection: str
) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    newer = QdrantStore(qdrant_client, scratch_collection, "new-models|512", PREFETCH)
    assert newer.has_policy(POLICY_A) is False
    assert newer.search_dense(POLICY_A, CATARACT, 5) == []


def test_delete_policy_removes_every_version_and_only_that_policy(
    store: QdrantStore, qdrant_client: QdrantClient, scratch_collection: str
) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    QdrantStore(qdrant_client, scratch_collection, "old|1", PREFETCH).replace_policy(
        POLICY_A, _policy(POLICY_A)
    )
    store.replace_policy(POLICY_B, _policy(POLICY_B))
    store.delete_policy(POLICY_A)
    assert store.has_policy(POLICY_A) is False
    assert store.has_policy(POLICY_B)
    assert qdrant_client.count(scratch_collection).count == len(_policy(POLICY_B))


def test_changed_dense_size_is_a_configuration_error(store: QdrantStore) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    wider = _item(POLICY_B, 1, (*CATARACT, 0.0), TERM_CATARACT)
    with pytest.raises(ConfigurationError, match="QDRANT_COLLECTION"):
        store.replace_policy(POLICY_B, [wider])


def test_batches_larger_than_one_upsert_are_all_stored(
    store: QdrantStore, qdrant_client: QdrantClient, scratch_collection: str
) -> None:
    many = [_item(POLICY_A, n, OTHER, TERM_ROOM) for n in range(1, 151)]
    store.replace_policy(POLICY_A, many)
    assert qdrant_client.count(scratch_collection).count == len(many)


def test_list_chunks_returns_first_pages_of_one_policy_in_order(store: QdrantStore) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    store.replace_policy(POLICY_B, _policy(POLICY_B))
    chunks = store.list_chunks(POLICY_A, max_page=2)
    assert [(c.policy_id, c.page) for c in chunks] == [(POLICY_A, 1), (POLICY_A, 2)]
    assert store.list_chunks("e" * 64, max_page=5) == []


def test_list_chunks_ignores_other_index_versions(
    qdrant_client: QdrantClient, scratch_collection: str, store: QdrantStore
) -> None:
    store.replace_policy(POLICY_A, _policy(POLICY_A))
    newer = QdrantStore(qdrant_client, scratch_collection, "other|1", prefetch_limit=PREFETCH)
    assert newer.list_chunks(POLICY_A, max_page=3) == []


def test_list_chunks_without_collection(store: QdrantStore) -> None:
    assert store.list_chunks(POLICY_A, max_page=1) == []
