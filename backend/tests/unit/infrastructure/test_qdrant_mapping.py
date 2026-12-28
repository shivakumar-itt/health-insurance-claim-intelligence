"""Qdrant store behaviour that needs no server: validation, payload mapping and point ids."""

from __future__ import annotations

import pytest
from qdrant_client import QdrantClient

from app.core.errors import ExternalServiceError, InvalidInputError
from app.domain.ports import IndexedChunk, PolicyChunk, SparseVector
from app.infrastructure.vector.qdrant_store import QdrantStore, _chunk, point_id

POLICY = "p" * 64


def _store() -> QdrantStore:
    # Never contacted: validation fails before any call.
    client = QdrantClient(url="http://127.0.0.1:1", check_compatibility=False)
    return QdrantStore(client, collection="unused", index_version="v1", prefetch_limit=5)


def _indexed(policy_id: str) -> IndexedChunk:
    chunk = PolicyChunk(policy_id=policy_id, chunk_id="c1", page=1, section=None, text="t")
    return IndexedChunk(chunk=chunk, dense=(0.1, 0.2), sparse=SparseVector((1,), (1.0,)))


def test_replacing_with_no_chunks_is_rejected() -> None:
    with pytest.raises(InvalidInputError, match="at least one"):
        _store().replace_policy(POLICY, [])


def test_chunks_of_another_policy_are_rejected() -> None:
    with pytest.raises(InvalidInputError, match="belong"):
        _store().replace_policy(POLICY, [_indexed("other")])


def test_point_ids_are_deterministic_and_scoped() -> None:
    assert point_id("v1", POLICY, "c1") == point_id("v1", POLICY, "c1")
    assert point_id("v1", POLICY, "c1") != point_id("v2", POLICY, "c1")
    assert point_id("v1", POLICY, "c1") != point_id("v1", "other", "c1")


def test_payload_maps_back_to_a_chunk() -> None:
    payload: dict[str, object] = {
        "policy_id": POLICY,
        "chunk_id": "c1",
        "page": 4,
        "section": "2. Waiting periods",
        "text": "synthetic",
        "index_version": "v1",
    }
    assert _chunk(payload) == PolicyChunk(POLICY, "c1", 4, "2. Waiting periods", "synthetic")


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {"policy_id": POLICY, "chunk_id": "c1", "page": 4, "section": None},
        {"policy_id": POLICY, "chunk_id": "c1", "page": "4", "section": None, "text": "t"},
        {"policy_id": POLICY, "chunk_id": "c1", "page": 4, "section": 7, "text": "t"},
    ],
)
def test_malformed_payloads_are_reported(payload: dict[str, object] | None) -> None:
    with pytest.raises(ExternalServiceError):
        _chunk(payload)
