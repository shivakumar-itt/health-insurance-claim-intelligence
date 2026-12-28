"""Development cache for language-model responses (saves request limits; spec 13.4).

The key is a SHA-256 of everything that shapes the answer: provider, model, generation options and
the full rendered prompt. Identical requests reuse the stored answer; anything else is a miss.
Settings refuse ``AI_CACHE_ENABLED=true`` in production, because cached answers can hold text read
from claim papers and cannot be traced back to a case for delete-case.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Final, Protocol

from app.core.logging import CONTEXT_KEY

logger = logging.getLogger(__name__)

CACHE_SUFFIX: Final = ".txt"
ENCODING: Final = "utf-8"


class ResponseCache(Protocol):
    def get(self, key: str) -> str | None: ...

    def put(self, key: str, response: str) -> None: ...


def cache_key(request: Mapping[str, object]) -> str:
    """Stable key for a request body (keys sorted, so dict order never matters)."""
    canonical = json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode(ENCODING)).hexdigest()


class FileResponseCache:
    """One text file per response, written atomically (a crash never leaves a half file)."""

    def __init__(self, cache_dir: Path) -> None:
        self._dir = cache_dir

    def _path(self, key: str) -> Path:
        if not key.isalnum():  # keys are hex digests; never let a key name a path
            msg = "Cache keys must be alphanumeric digests"
            raise ValueError(msg)
        return self._dir / f"{key}{CACHE_SUFFIX}"

    def get(self, key: str) -> str | None:
        path = self._path(key)
        try:
            return path.read_text(encoding=ENCODING)
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError):
            logger.warning(
                "Unreadable response-cache entry ignored", extra={CONTEXT_KEY: {"key": key}}
            )
            return None

    def put(self, key: str, response: str) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self._dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding=ENCODING) as handle:
                handle.write(response)
            Path(tmp_name).replace(self._path(key))
        except OSError:
            Path(tmp_name).unlink(missing_ok=True)
            logger.warning(
                "Could not write response-cache entry", extra={CONTEXT_KEY: {"key": key}}
            )
