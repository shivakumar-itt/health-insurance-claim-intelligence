"""Search index of approved plan documents. It shares the store of uploaded policies, under ids that
can never be a policy's, so an uploaded copy of the same document has its own index."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from app.domain.plan_config import PlanSource
from app.domain.plans import PlanDocument, PlanVersion
from app.domain.ports import FileStorage, PolicyChunk, VectorStore
from app.services.policy_index import PolicyIndexingService, RetrievalService
from app.services.uploads import PDF_SUFFIX

PLAN_FOLDER: Final = "plans"


def plan_storage_key(plan_id: str, document_hash: str) -> str:
    return f"{PLAN_FOLDER}/{plan_id}/{document_hash}{PDF_SUFFIX}"


def plan_index_id(plan_id: str, document: PlanDocument) -> str:
    return f"plan-{plan_id}-{document.content_hash}"


class PlanDocumentIndex:
    def __init__(
        self,
        indexing: PolicyIndexingService,
        retrieval: RetrievalService,
        store: VectorStore,
        storage: FileStorage,
    ) -> None:
        self._indexing = indexing
        self._retrieval = retrieval
        self._store = store
        self._storage = storage

    def ensure(self, plan: PlanSource, version: PlanVersion) -> None:
        """Index the documents that describe the plan (not those with price tables only)."""
        for document in _described_in(plan, version):
            index_id = plan_index_id(plan.id, document)
            if not self._store.has_policy(index_id):
                data = self._storage.read(plan_storage_key(plan.id, document.content_hash))
                self._indexing.index_document(index_id, data, f"{document.key}{PDF_SUFFIX}")

    def drop_replaced(self, old: PlanVersion, new: PlanVersion) -> None:
        kept = {document.content_hash for document in new.content.documents}
        for document in old.content.documents:
            if document.content_hash not in kept:
                self._store.delete_policy(plan_index_id(old.plan_id, document))

    def search(
        self, plan: PlanSource, version: PlanVersion, queries: Iterable[str], limit: int
    ) -> list[tuple[PlanDocument, PolicyChunk]]:
        """Passages of this plan's approved documents, at most ``limit``."""
        found: dict[tuple[str, str], tuple[PlanDocument, PolicyChunk]] = {}
        documents = _described_in(plan, version)
        for query in dict.fromkeys(queries):
            for document in documents:
                for chunk in self._retrieval.search(plan_index_id(plan.id, document), query):
                    found.setdefault((document.key, chunk.chunk_id), (document, chunk))
        return list(found.values())[:limit]


def _described_in(plan: PlanSource, version: PlanVersion) -> list[PlanDocument]:
    keys = {document.key for document in plan.documents if document.read_details}
    return [document for document in version.content.documents if document.key in keys]
