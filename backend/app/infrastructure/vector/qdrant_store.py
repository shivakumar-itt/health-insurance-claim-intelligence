"""``VectorStore`` on Qdrant: one collection of policy chunks, hybrid search with RRF.

Each point has a dense vector, a BM25 sparse vector (IDF applied by Qdrant) and a payload with
``policy_id``, ``page``, ``section``, ``chunk_id``, ``text`` and ``index_version``. Every read and
write is filtered by ``policy_id`` and by the store's ``index_version`` (embedding models + chunk
size): when either changes, existing policies stop matching and are indexed again (spec 13.4).
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Final

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from app.core.errors import ConfigurationError, ExternalServiceError, InvalidInputError
from app.core.logging import CONTEXT_KEY
from app.domain.ports import (
    DenseVector,
    IndexedChunk,
    PolicyChunk,
    RetrievedChunk,
    SparseVector,
)

logger = logging.getLogger(__name__)

DENSE_VECTOR: Final = "dense"
SPARSE_VECTOR: Final = "bm25"
DENSE_DISTANCE: Final = models.Distance.COSINE

POLICY_ID_KEY: Final = "policy_id"
INDEX_VERSION_KEY: Final = "index_version"
CHUNK_ID_KEY: Final = "chunk_id"
PAGE_KEY: Final = "page"
SECTION_KEY: Final = "section"
TEXT_KEY: Final = "text"
FILTER_KEYS: Final = (POLICY_ID_KEY, INDEX_VERSION_KEY)

UPSERT_BATCH_SIZE: Final = 64
SCROLL_PAGE_SIZE: Final = 256
# Fixed namespace so point IDs are deterministic: re-indexing overwrites instead of duplicating.
POINT_ID_NAMESPACE: Final = uuid.UUID("6f1d2a8e-3b5c-4f7a-9e0d-2c4b6a8f1e3d")
VECTOR_STORE_COMPONENT_NAME: Final = "vector_store"

QDRANT_ERRORS: Final = (UnexpectedResponse, ResponseHandlingException)


@contextmanager
def _translate_errors(action: str) -> Iterator[None]:
    try:
        yield
    except QDRANT_ERRORS as exc:
        logger.warning("Vector store call failed", extra={CONTEXT_KEY: {"action": action}})
        msg = "The vector store is unavailable; try again later"
        raise ExternalServiceError(msg) from exc


def point_id(index_version: str, policy_id: str, chunk_id: str) -> str:
    return str(uuid.uuid5(POINT_ID_NAMESPACE, f"{index_version}\n{policy_id}\n{chunk_id}"))


class QdrantStore:
    def __init__(
        self, client: QdrantClient, collection: str, index_version: str, prefetch_limit: int
    ) -> None:
        self._client = client
        self._collection = collection
        self._index_version = index_version
        self._prefetch_limit = prefetch_limit
        self._collection_lock = threading.Lock()

    # ------------------------------------------------------------ filters

    def _policy_filter(self, policy_id: str) -> models.Filter:
        return models.Filter(
            must=[
                models.FieldCondition(key=POLICY_ID_KEY, match=models.MatchValue(value=policy_id)),
                models.FieldCondition(
                    key=INDEX_VERSION_KEY, match=models.MatchValue(value=self._index_version)
                ),
            ]
        )

    def _collection_exists(self) -> bool:
        with _translate_errors("collection_exists"):
            return self._client.collection_exists(self._collection)

    # ------------------------------------------------------------ port

    def has_policy(self, policy_id: str) -> bool:
        if not self._collection_exists():
            return False
        with _translate_errors("count"):
            result = self._client.count(
                self._collection, count_filter=self._policy_filter(policy_id), exact=True
            )
        return result.count > 0

    def replace_policy(self, policy_id: str, chunks: Sequence[IndexedChunk]) -> None:
        if not chunks:
            msg = "A policy must have at least one chunk to index"
            raise InvalidInputError(msg)
        if any(item.chunk.policy_id != policy_id for item in chunks):
            msg = "Every chunk must belong to the policy being indexed"
            raise InvalidInputError(msg)
        self._ensure_collection(dense_size=len(chunks[0].dense))
        with _translate_errors("replace_policy"):
            self._client.delete(
                self._collection,
                points_selector=models.FilterSelector(filter=self._policy_filter(policy_id)),
            )
            for start in range(0, len(chunks), UPSERT_BATCH_SIZE):
                batch = chunks[start : start + UPSERT_BATCH_SIZE]
                self._client.upsert(self._collection, points=[self._point(c) for c in batch])
        logger.info("Policy indexed", extra={CONTEXT_KEY: {"chunks": len(chunks)}})

    def search(
        self, policy_id: str, dense: DenseVector, sparse: SparseVector, limit: int
    ) -> list[RetrievedChunk]:
        if not self._collection_exists():
            return []
        policy_filter = self._policy_filter(policy_id)
        sparse_query = models.SparseVector(indices=list(sparse.indices), values=list(sparse.values))
        with _translate_errors("search"):
            response = self._client.query_points(
                self._collection,
                prefetch=[
                    models.Prefetch(
                        query=list(dense),
                        using=DENSE_VECTOR,
                        filter=policy_filter,
                        limit=self._prefetch_limit,
                    ),
                    models.Prefetch(
                        query=sparse_query,
                        using=SPARSE_VECTOR,
                        filter=policy_filter,
                        limit=self._prefetch_limit,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                query_filter=policy_filter,
                limit=limit,
                with_payload=True,
            )
        return [RetrievedChunk(chunk=_chunk(p.payload), score=p.score) for p in response.points]

    def search_dense(self, policy_id: str, dense: DenseVector, limit: int) -> list[RetrievedChunk]:
        """Dense-only search, for the evaluation baseline (Phase 6). Same filtering."""
        if not self._collection_exists():
            return []
        with _translate_errors("search_dense"):
            response = self._client.query_points(
                self._collection,
                query=list(dense),
                using=DENSE_VECTOR,
                query_filter=self._policy_filter(policy_id),
                limit=limit,
                with_payload=True,
            )
        return [RetrievedChunk(chunk=_chunk(p.payload), score=p.score) for p in response.points]

    def list_chunks(self, policy_id: str, max_page: int) -> list[PolicyChunk]:
        if not self._collection_exists():
            return []
        page_filter = self._policy_filter(policy_id)
        page_filter.must = [  # type narrowing: _policy_filter always builds a list
            *(page_filter.must if isinstance(page_filter.must, list) else []),
            models.FieldCondition(key=PAGE_KEY, range=models.Range(lte=max_page)),
        ]
        chunks: list[PolicyChunk] = []
        offset: models.ExtendedPointId | None = None
        with _translate_errors("list_chunks"):
            while True:
                points, offset = self._client.scroll(
                    self._collection,
                    scroll_filter=page_filter,
                    limit=SCROLL_PAGE_SIZE,
                    offset=offset,
                    with_payload=True,
                    with_vectors=False,
                )
                chunks.extend(_chunk(point.payload) for point in points)
                if offset is None:
                    break
        return sorted(chunks, key=lambda chunk: (chunk.page, chunk.chunk_id))

    def delete_policy(self, policy_id: str) -> None:
        """Remove the policy's chunks from every index version."""
        if not self._collection_exists():
            return
        only_policy = models.Filter(
            must=[
                models.FieldCondition(key=POLICY_ID_KEY, match=models.MatchValue(value=policy_id))
            ]
        )
        with _translate_errors("delete_policy"):
            self._client.delete(
                self._collection, points_selector=models.FilterSelector(filter=only_policy)
            )

    # ------------------------------------------------------------ collection

    def _ensure_collection(self, dense_size: int) -> None:
        with self._collection_lock:
            if self._collection_exists():
                self._check_dense_size(dense_size)
                return
            with _translate_errors("create_collection"):
                self._client.create_collection(
                    self._collection,
                    vectors_config={
                        DENSE_VECTOR: models.VectorParams(size=dense_size, distance=DENSE_DISTANCE)
                    },
                    sparse_vectors_config={
                        SPARSE_VECTOR: models.SparseVectorParams(modifier=models.Modifier.IDF)
                    },
                )
                for key in FILTER_KEYS:
                    self._client.create_payload_index(
                        self._collection,
                        field_name=key,
                        field_schema=models.PayloadSchemaType.KEYWORD,
                    )
            logger.info(
                "Vector collection created", extra={CONTEXT_KEY: {"dense_size": dense_size}}
            )

    def _check_dense_size(self, dense_size: int) -> None:
        with _translate_errors("get_collection"):
            info = self._client.get_collection(self._collection)
        vectors = info.config.params.vectors
        existing = vectors.get(DENSE_VECTOR) if isinstance(vectors, dict) else None
        if existing is None or existing.size != dense_size:
            msg = (
                f"Qdrant collection '{self._collection}' was created for a different dense "
                "embedding size; set a new QDRANT_COLLECTION after changing DENSE_EMBEDDING_MODEL"
            )
            raise ConfigurationError(msg)

    def _point(self, item: IndexedChunk) -> models.PointStruct:
        chunk = item.chunk
        return models.PointStruct(
            id=point_id(self._index_version, chunk.policy_id, chunk.chunk_id),
            vector={
                DENSE_VECTOR: list(item.dense),
                SPARSE_VECTOR: models.SparseVector(
                    indices=list(item.sparse.indices), values=list(item.sparse.values)
                ),
            },
            payload={
                POLICY_ID_KEY: chunk.policy_id,
                INDEX_VERSION_KEY: self._index_version,
                CHUNK_ID_KEY: chunk.chunk_id,
                PAGE_KEY: chunk.page,
                SECTION_KEY: chunk.section,
                TEXT_KEY: chunk.text,
            },
        )


def _chunk(payload: dict[str, object] | None) -> PolicyChunk:
    if payload is None:
        msg = "Vector store returned a point without payload"
        raise ExternalServiceError(msg)
    try:
        page = payload[PAGE_KEY]
        section = payload[SECTION_KEY]
        if not isinstance(page, int) or not (section is None or isinstance(section, str)):
            raise TypeError(PAGE_KEY)
        return PolicyChunk(
            policy_id=str(payload[POLICY_ID_KEY]),
            chunk_id=str(payload[CHUNK_ID_KEY]),
            page=page,
            section=section,
            text=str(payload[TEXT_KEY]),
        )
    except (KeyError, TypeError) as exc:
        msg = "Vector store returned a malformed chunk"
        raise ExternalServiceError(msg) from exc


class QdrantProbe:
    """Health probe: can we list collections?"""

    name: str = VECTOR_STORE_COMPONENT_NAME

    def __init__(self, client: QdrantClient) -> None:
        self._client = client

    def is_healthy(self) -> bool:
        try:
            self._client.get_collections()
        except QDRANT_ERRORS:
            logger.warning("Vector store health probe failed", exc_info=True)
            return False
        return True
