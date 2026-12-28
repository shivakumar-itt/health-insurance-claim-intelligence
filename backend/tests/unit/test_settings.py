from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.settings import POSTGRES_DRIVER, PROJECT_ROOT, AppEnvironment, Settings
from tests.conftest import ENV_EXAMPLE_FILE


def _env_example_keys() -> set[str]:
    keys: set[str] = set()
    for raw_line in ENV_EXAMPLE_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            keys.add(line.split("=", 1)[0].strip().upper())
    return keys


def test_env_example_documents_every_setting() -> None:
    missing = {name.upper() for name in Settings.model_fields} - _env_example_keys()
    assert not missing, f".env.example is missing: {sorted(missing)}"


def test_env_example_values_are_valid() -> None:
    loaded = Settings(_env_file=ENV_EXAMPLE_FILE)
    assert loaded.api_prefix.startswith("/")


def test_missing_required_setting_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_NAME", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_wildcard_cors_origin_is_rejected() -> None:
    with pytest.raises(ValidationError, match="CORS_ALLOWED_ORIGINS"):
        Settings(_env_file=ENV_EXAMPLE_FILE, cors_allowed_origins=["*"])


@pytest.mark.parametrize("prefix", ["api", "/api/", "/API", ""])
def test_invalid_api_prefix_is_rejected(prefix: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=ENV_EXAMPLE_FILE, api_prefix=prefix)


def test_database_url_is_built_from_parts_and_hides_password(settings: Settings) -> None:
    url = settings.database_url
    assert url.drivername == POSTGRES_DRIVER
    assert url.host == settings.postgres_host
    assert url.port == settings.postgres_port
    assert url.database == settings.postgres_db
    secret = settings.postgres_password.get_secret_value()
    assert secret not in str(url)
    assert secret not in repr(settings)


def test_settings_are_immutable(settings: Settings) -> None:
    with pytest.raises(ValidationError):
        settings.api_port = 1  # type: ignore[misc]


def test_response_cache_is_refused_in_production() -> None:
    with pytest.raises(ValidationError, match="AI_CACHE_ENABLED"):
        Settings(
            _env_file=ENV_EXAMPLE_FILE, app_env=AppEnvironment.PRODUCTION, ai_cache_enabled=True
        )


def test_empty_optional_values_mean_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "  ")
    monkeypatch.setenv("OPENROUTER_MODEL", "")
    loaded = Settings(_env_file=ENV_EXAMPLE_FILE)
    assert loaded.openrouter_api_key is None
    assert loaded.openrouter_model is None


def test_optional_keys_must_still_be_present(tmp_path: Path) -> None:
    lines = ENV_EXAMPLE_FILE.read_text(encoding="utf-8").splitlines()
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(line for line in lines if not line.startswith("OPENROUTER_API_KEY=")),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="openrouter_api_key"):
        Settings(_env_file=env_file)


def test_relative_paths_resolve_against_the_project_root() -> None:
    loaded = Settings(_env_file=ENV_EXAMPLE_FILE)
    for path in (
        loaded.storage_dir,
        loaded.prompts_dir,
        loaded.ai_cache_dir,
        loaded.embedding_cache_dir,
    ):
        assert path.is_absolute()
        assert path.is_relative_to(PROJECT_ROOT)
