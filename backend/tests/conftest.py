"""Shared fixtures. Settings for tests come from the real .env (or .env.example if absent),
so tests never carry their own copies of configuration values. The document reader is not loaded
at start: a test that needs it loads it itself."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.settings import PROJECT_ROOT, AppEnvironment, Settings

ENV_EXAMPLE_FILE = PROJECT_ROOT / ".env.example"
LOCAL_ENV_FILE = PROJECT_ROOT / ".env"


def resolve_env_file() -> Path:
    return LOCAL_ENV_FILE if LOCAL_ENV_FILE.exists() else ENV_EXAMPLE_FILE


def load_test_settings(**overrides: object) -> Settings:
    loaded = Settings(_env_file=resolve_env_file())
    return loaded.model_copy(
        update={"app_env": AppEnvironment.TEST, "docling_preload": False, **overrides}
    )


@pytest.fixture
def settings() -> Settings:
    return load_test_settings()
