"""``FileStorage`` on the local disk, under ``STORAGE_DIR``.

Keys are relative, slash-separated paths such as ``cases/<case-id>/<document-id>.pdf``. Every key
is validated and resolved inside the storage root, so a key can never reach outside it.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Final

from app.core.errors import InvalidInputError, NotFoundError
from app.core.logging import CONTEXT_KEY

logger = logging.getLogger(__name__)

KEY_SEPARATOR: Final = "/"
# Each segment: letters, digits, dot, underscore, hyphen; not "." or "..".
_SEGMENT: Final = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]+$")
TEMP_SUFFIX: Final = ".partial"


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        segments = key.split(KEY_SEPARATOR)
        if not key or not all(_SEGMENT.match(segment) for segment in segments):
            msg = "Invalid storage key"
            raise InvalidInputError(msg)
        path = self._root.joinpath(*segments).resolve()
        if not path.is_relative_to(self._root) or path == self._root:
            msg = "Invalid storage key"
            raise InvalidInputError(msg)
        return path

    def save(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=TEMP_SUFFIX)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            Path(tmp_name).replace(path)
        except OSError:
            Path(tmp_name).unlink(missing_ok=True)
            raise

    def read(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            msg = "Stored file not found"
            raise NotFoundError(msg) from exc

    def delete_prefix(self, prefix: str) -> int:
        """Delete the folder ``prefix`` (a key path, matched by whole segments) and its files."""
        folder = self._path(prefix)
        if not folder.exists():
            return 0
        if folder.is_file():
            folder.unlink()
            return 1
        removed = sum(1 for item in folder.rglob("*") if item.is_file())
        shutil.rmtree(folder)
        logger.info("Stored files deleted", extra={CONTEXT_KEY: {"count": removed}})
        return removed
