from __future__ import annotations

from pathlib import Path

import pytest

from app.core.errors import InvalidInputError, NotFoundError
from app.infrastructure.storage.local_file_storage import LocalFileStorage

PDF_BYTES = b"%PDF-1.7 synthetic"


@pytest.fixture
def storage(tmp_path: Path) -> LocalFileStorage:
    return LocalFileStorage(tmp_path / "uploads")


def test_save_then_read_round_trips(storage: LocalFileStorage) -> None:
    storage.save("cases/c1/d1.pdf", PDF_BYTES)
    assert storage.read("cases/c1/d1.pdf") == PDF_BYTES


def test_save_overwrites_without_leaving_partial_files(
    storage: LocalFileStorage, tmp_path: Path
) -> None:
    storage.save("cases/c1/d1.pdf", b"old")
    storage.save("cases/c1/d1.pdf", b"new")
    assert storage.read("cases/c1/d1.pdf") == b"new"
    assert [p.name for p in (tmp_path / "uploads" / "cases" / "c1").iterdir()] == ["d1.pdf"]


def test_reading_a_missing_key_is_not_found(storage: LocalFileStorage) -> None:
    with pytest.raises(NotFoundError):
        storage.read("cases/c1/missing.pdf")


@pytest.mark.parametrize(
    "key",
    [
        "",
        "../outside.pdf",
        "cases/../../outside.pdf",
        "/etc/passwd",
        "cases//d.pdf",
        ".",
        "..",
        "cases/./d.pdf",
        "C:/windows/x",
        "cases\\d.pdf",
        "cases/d .pdf",
    ],
)
def test_keys_cannot_escape_or_be_ambiguous(storage: LocalFileStorage, key: str) -> None:
    with pytest.raises(InvalidInputError):
        storage.save(key, PDF_BYTES)


def test_delete_prefix_removes_only_that_case(storage: LocalFileStorage) -> None:
    storage.save("cases/ab/d1.pdf", PDF_BYTES)
    storage.save("cases/ab/d2.pdf", PDF_BYTES)
    storage.save("cases/abc/d3.pdf", PDF_BYTES)  # shares a text prefix, not a folder
    assert storage.delete_prefix("cases/ab") == 2
    with pytest.raises(NotFoundError):
        storage.read("cases/ab/d1.pdf")
    assert storage.read("cases/abc/d3.pdf") == PDF_BYTES


def test_delete_prefix_on_a_single_file_and_missing_folder(storage: LocalFileStorage) -> None:
    storage.save("cases/c1/d1.pdf", PDF_BYTES)
    assert storage.delete_prefix("cases/c1/d1.pdf") == 1
    assert storage.delete_prefix("cases/never") == 0


def test_delete_prefix_rejects_the_root_itself(storage: LocalFileStorage) -> None:
    with pytest.raises(InvalidInputError):
        storage.delete_prefix("")
