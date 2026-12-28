"""Architecture guard: dependencies point inward (api -> services -> domain <- infrastructure)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[2] / "app"

# The domain may use the standard library, app.core (pure Python), and pure computation
# libraries from the approved stack. Nothing that talks to frameworks, I/O or AI services.
DOMAIN_ALLOWED_THIRD_PARTY = frozenset({"dateutil", "rapidfuzz"})
DOMAIN_FORBIDDEN_APP_PACKAGES = ("app.api", "app.services", "app.infrastructure", "app.container")
SERVICES_FORBIDDEN_APP_PACKAGES = ("app.api", "app.infrastructure", "app.container")
STDLIB = frozenset(__import__("sys").stdlib_module_names)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text("utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _python_files(package: str) -> list[Path]:
    return sorted((APP_DIR / package).rglob("*.py"))


@pytest.mark.parametrize("path", _python_files("domain"), ids=lambda p: p.name)
def test_domain_is_pure(path: Path) -> None:
    for name in _imports(path):
        top = name.split(".")[0]
        if top == "app":
            assert not name.startswith(DOMAIN_FORBIDDEN_APP_PACKAGES), f"{path.name}: {name}"
            assert name.startswith(("app.domain", "app.core.errors")), f"{path.name}: {name}"
        else:
            allowed = top in STDLIB or top in DOMAIN_ALLOWED_THIRD_PARTY or top == "__future__"
            assert allowed, f"{path.name} imports {name}"


@pytest.mark.parametrize("path", _python_files("services"), ids=lambda p: p.name)
def test_services_do_not_depend_on_adapters_or_api(path: Path) -> None:
    for name in _imports(path):
        assert not name.startswith(SERVICES_FORBIDDEN_APP_PACKAGES), f"{path.name}: {name}"
