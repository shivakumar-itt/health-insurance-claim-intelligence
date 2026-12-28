"""Shared lazy loading for FastEmbed models (dense and sparse).

Models are loaded on first use, not at application start-up, so the API starts quickly and the
health endpoint works before any model has been downloaded. Loading is guarded by a lock so two
concurrent first requests do not load the model twice.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Generic, TypeVar

from app.core.errors import ExternalServiceError
from app.core.logging import CONTEXT_KEY

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT")


class LazyModel(Generic[ModelT]):
    def __init__(self, model_name: str, cache_dir: Path, factory: Callable[[str, str], ModelT]):
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._factory = factory
        self._model: ModelT | None = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def get(self) -> ModelT:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    self._model = self._load()
        return self._model

    def _load(self) -> ModelT:
        logger.info("Loading embedding model", extra={CONTEXT_KEY: {"model": self._model_name}})
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            return self._factory(self._model_name, str(self._cache_dir))
        except (OSError, ValueError, RuntimeError) as exc:
            # Download failures surface as OSError/RuntimeError; unknown model names as ValueError.
            msg = f"Embedding model '{self._model_name}' could not be loaded"
            raise ExternalServiceError(msg) from exc
