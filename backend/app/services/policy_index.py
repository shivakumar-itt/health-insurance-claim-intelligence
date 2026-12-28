"""Policy indexing (parse, embed, store) and retrieval, always scoped to one policy."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from app.core.errors import InvalidInputError, NotFoundError, UnreadableDocumentError
from app.core.logging import CONTEXT_KEY
from app.domain.ports import (
    DenseEmbedder,
    DocumentParser,
    FileStorage,
    IndexedChunk,
    PolicyChunk,
    SparseEmbedder,
    VectorStore,
)
from app.services.uploads import content_hash, policy_folder, policy_storage_key

logger = logging.getLogger(__name__)

CHUNK_ID_WIDTH: Final = 5  # zero-padded so ids sort in reading order
POLICY_ID_LENGTH: Final = 64  # hex SHA-256


@dataclass(frozen=True, slots=True)
class IndexedPolicy:
    policy_id: str
    storage_key: str
    page_count: int | None  # None when an existing index was reused (the file was not parsed)
    newly_indexed: bool


class PolicyIndexingService:
    def __init__(
        self,
        parser: DocumentParser,
        dense: DenseEmbedder,
        sparse: SparseEmbedder,
        store: VectorStore,
        storage: FileStorage,
    ) -> None:
        self._parser = parser
        self._dense = dense
        self._sparse = sparse
        self._store = store
        self._storage = storage

    def ingest(self, data: bytes, file_name: str) -> IndexedPolicy:
        """Store the policy once per content and index it unless an up-to-date index exists."""
        policy_id = content_hash(data)
        key = policy_storage_key(policy_id)
        self._storage.save(key, data)
        if self._store.has_policy(policy_id):
            logger.info("Policy index reused", extra={CONTEXT_KEY: {"policy_id": policy_id}})
            return IndexedPolicy(policy_id, key, None, newly_indexed=False)
        return IndexedPolicy(
            policy_id, key, self.index_document(policy_id, data, file_name), newly_indexed=True
        )

    def index_document(self, index_id: str, data: bytes, file_name: str) -> int:
        """Parse, embed and store a document under ``index_id``; return its number of pages."""
        parsed = self._parser.parse(data, file_name)
        if not parsed.chunks:
            msg = "No text could be read from the policy document"
            raise UnreadableDocumentError(msg)
        chunks = [
            PolicyChunk(index_id, f"{n:0{CHUNK_ID_WIDTH}d}", c.page, c.section, c.text)
            for n, c in enumerate(parsed.chunks)
        ]
        texts = [chunk.text for chunk in chunks]
        dense = self._dense.embed_documents(texts)
        sparse = self._sparse.embed_documents(texts)
        self._store.replace_policy(
            index_id,
            [
                IndexedChunk(chunk=c, dense=d, sparse=s)
                for c, d, s in zip(chunks, dense, sparse, strict=True)
            ],
        )
        return parsed.page_count

    def ingest_stored(self, policy_id: str, file_name: str) -> IndexedPolicy:
        """Reuse a policy uploaded earlier, by its id (indexed again if the index changed)."""
        if len(policy_id) != POLICY_ID_LENGTH or not policy_id.isalnum():
            msg = "Unknown policy id"
            raise InvalidInputError(msg)
        try:
            data = self._storage.read(policy_storage_key(policy_id))
        except NotFoundError as exc:
            msg = "No stored policy has this id; upload the policy again"
            raise InvalidInputError(msg) from exc
        return self.ingest(data, file_name)

    def remove(self, policy_id: str) -> None:
        """Delete the policy's index and stored file (only when no case uses it any more)."""
        self._store.delete_policy(policy_id)
        self._storage.delete_prefix(policy_folder(policy_id))


class RetrievalService:
    """Hybrid search over one policy's chunks."""

    def __init__(
        self, dense: DenseEmbedder, sparse: SparseEmbedder, store: VectorStore, top_k: int
    ) -> None:
        self._dense = dense
        self._sparse = sparse
        self._store = store
        self._top_k = top_k

    def search(self, policy_id: str, query: str) -> list[PolicyChunk]:
        hits = self._store.search(
            policy_id, self._dense.embed_query(query), self._sparse.embed_query(query), self._top_k
        )
        return [hit.chunk for hit in hits]

    def first_pages(self, policy_id: str, max_page: int) -> Sequence[PolicyChunk]:
        return self._store.list_chunks(policy_id, max_page)
