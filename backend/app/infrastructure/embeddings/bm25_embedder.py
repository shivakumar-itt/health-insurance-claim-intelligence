"""Sparse BM25 vectors through FastEmbed (``Qdrant/bm25``), run locally.

FastEmbed produces term frequencies; Qdrant applies the IDF part at search time (the collection's
sparse vector is created with ``Modifier.IDF`` in ``qdrant_store.py``).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from app.domain.ports import SparseVector
from app.infrastructure.embeddings.fastembed_base import LazyModel

if TYPE_CHECKING:
    from fastembed import SparseEmbedding, SparseTextEmbedding


def _load(model_name: str, cache_dir: str) -> SparseTextEmbedding:
    from fastembed import SparseTextEmbedding  # noqa: PLC0415 - slow import, loaded on first use

    return SparseTextEmbedding(model_name=model_name, cache_dir=cache_dir)


def _to_port(embedding: SparseEmbedding) -> SparseVector:
    return SparseVector(
        indices=tuple(int(index) for index in embedding.indices),
        values=tuple(float(value) for value in embedding.values),
    )


class Bm25Embedder:
    def __init__(self, model_name: str, cache_dir: Path, batch_size: int) -> None:
        self._model = LazyModel(model_name, cache_dir, _load)
        self._batch_size = batch_size

    @property
    def model_name(self) -> str:
        return self._model.model_name

    def embed_documents(self, texts: Sequence[str]) -> list[SparseVector]:
        if not texts:
            return []
        embeddings = self._model.get().passage_embed(list(texts), batch_size=self._batch_size)
        return [_to_port(embedding) for embedding in embeddings]

    def embed_query(self, text: str) -> SparseVector:
        return _to_port(next(iter(self._model.get().query_embed(text))))
