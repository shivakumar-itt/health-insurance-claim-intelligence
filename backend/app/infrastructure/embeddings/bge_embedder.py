"""Dense embeddings with BAAI/bge-small-en-v1.5, run locally through FastEmbed (ONNX, CPU).

The model name comes from ``DENSE_EMBEDDING_MODEL``. Passages and queries use FastEmbed's
``passage_embed`` / ``query_embed`` so model-specific conventions are applied by the library.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from app.domain.ports import DenseVector
from app.infrastructure.embeddings.fastembed_base import LazyModel

if TYPE_CHECKING:
    from fastembed import TextEmbedding


def _load(model_name: str, cache_dir: str) -> TextEmbedding:
    from fastembed import TextEmbedding  # noqa: PLC0415 - slow import, loaded on first use

    return TextEmbedding(model_name=model_name, cache_dir=cache_dir)


class BgeEmbedder:
    def __init__(self, model_name: str, cache_dir: Path, batch_size: int) -> None:
        self._model = LazyModel(model_name, cache_dir, _load)
        self._batch_size = batch_size

    @property
    def model_name(self) -> str:
        return self._model.model_name

    def embed_documents(self, texts: Sequence[str]) -> list[DenseVector]:
        if not texts:
            return []
        vectors = self._model.get().passage_embed(list(texts), batch_size=self._batch_size)
        return [tuple(float(value) for value in vector) for vector in vectors]

    def embed_query(self, text: str) -> DenseVector:
        vector = next(iter(self._model.get().query_embed(text)))
        return tuple(float(value) for value in vector)

    def token_counts(self, texts: Sequence[str]) -> list[int]:
        """Tokens per text, special tokens included, as the model sees them."""
        model = self._model.get()
        return [model.token_count(text) for text in texts]
