"""The single source of runtime configuration.

Every value is read from environment variables (or the project-root ``.env`` file).
No field has a default: a missing value fails fast at startup instead of silently
falling back to a value hidden in code. ``.env.example`` documents every key.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated, Self

from pydantic import (
    AnyHttpUrl,
    BeforeValidator,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

# backend/app/core/settings.py -> parents[3] is the repository root.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

# The SQLAlchemy dialect+driver this code base is written against (psycopg 3).
# A code-level choice tied to the installed driver, not deployment configuration.
POSTGRES_DRIVER = "postgresql+psycopg"

MIN_TCP_PORT = 1
MAX_TCP_PORT = 65_535

Port = Annotated[int, Field(ge=MIN_TCP_PORT, le=MAX_TCP_PORT)]
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
MIN_SCORE = 0.0
MAX_SCORE = 100.0
Score = Annotated[float, Field(ge=MIN_SCORE, le=MAX_SCORE)]
PositiveFloat = Annotated[float, Field(gt=0)]
MIN_TEMPERATURE = 0.0
MAX_TEMPERATURE = 2.0
Temperature = Annotated[float, Field(ge=MIN_TEMPERATURE, le=MAX_TEMPERATURE)]
NonEmptyStr = Annotated[str, Field(min_length=1)]


def _empty_to_none(value: object) -> object:
    """An optional key must still be present in .env, but may be left empty (= not set)."""
    return None if isinstance(value, str) and not value.strip() else value


OptionalSecret = Annotated[SecretStr | None, BeforeValidator(_empty_to_none)]
OptionalStr = Annotated[str | None, BeforeValidator(_empty_to_none)]


class AppEnvironment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class AIProvider(StrEnum):
    """Language-model providers with an adapter in app/infrastructure/ai."""

    OPENROUTER = "openrouter"
    HUGGINGFACE = "huggingface"
    GROQ = "groq"


OptionalProvider = Annotated[AIProvider | None, BeforeValidator(_empty_to_none)]


class Settings(BaseSettings):
    """Application settings. Construct once in the composition root and inject."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",  # .env also carries Docker Compose and Vite keys
        frozen=True,
        case_sensitive=False,
    )

    # ---- Application
    app_name: str = Field(min_length=1)
    app_env: AppEnvironment
    log_level: LogLevel

    # ---- Backend API
    api_host: str = Field(min_length=1)
    api_port: Port
    api_prefix: str = Field(pattern=r"^/[a-z0-9/_-]*[a-z0-9_-]$")
    api_reload: bool
    cors_allowed_origins: list[str]
    request_id_header: str = Field(min_length=1)

    # ---- PostgreSQL
    postgres_host: str = Field(min_length=1)
    postgres_port: Port
    postgres_user: str = Field(min_length=1)
    postgres_password: SecretStr
    postgres_db: str = Field(min_length=1)
    db_pool_size: PositiveInt
    db_max_overflow: NonNegativeInt
    db_pool_timeout_seconds: PositiveInt
    db_connect_timeout_seconds: PositiveInt

    # ---- Rules and matching
    rules_dir: Path
    name_match_likely_same_threshold: Score
    text_match_likely_same_threshold: Score

    # ---- File storage and uploads
    storage_dir: Path
    upload_max_file_bytes: PositiveInt
    upload_max_files: PositiveInt

    # ---- Analysis
    analysis_config_file: Path
    retrieval_top_k: PositiveInt
    quote_match_threshold: Score
    max_explained_findings: NonNegativeInt
    date_day_first: bool
    extraction_max_chars: PositiveInt
    cases_list_limit: PositiveInt

    # ---- Questions about a finished analysis (chat)
    chat_question_max_chars: PositiveInt
    chat_context_messages: NonNegativeInt
    chat_list_limit: PositiveInt
    chat_conversation_keep_days: PositiveInt

    # ---- Insurance plans read from insurers' public documents
    plans_config_dir: Path
    plan_download_client_name: NonEmptyStr
    plan_download_timeout_seconds: PositiveFloat
    plan_download_max_bytes: PositiveInt
    plan_download_max_redirects: NonNegativeInt

    # ---- Document parsing and chunking (Docling)
    docling_ocr_enabled: bool
    docling_table_structure_enabled: bool
    docling_preload: bool
    chunk_max_tokens: PositiveInt

    # ---- Embeddings (FastEmbed, run locally)
    dense_embedding_model: NonEmptyStr
    sparse_embedding_model: NonEmptyStr
    embedding_cache_dir: Path
    embedding_batch_size: PositiveInt

    # ---- Vector store (Qdrant)
    qdrant_url: AnyHttpUrl
    qdrant_api_key: OptionalSecret
    qdrant_collection: NonEmptyStr = Field(pattern=r"^[A-Za-z0-9_-]+$")
    qdrant_timeout_seconds: PositiveInt
    retrieval_prefetch_limit: PositiveInt

    # ---- Language model (shared by every provider)
    ai_provider: AIProvider
    chat_ai_provider: OptionalProvider  # the chatbot only; None: the same as ai_provider
    prompts_dir: Path
    ai_temperature: Temperature
    ai_max_output_tokens: PositiveInt
    ai_timeout_seconds: PositiveFloat
    ai_max_retries: NonNegativeInt
    ai_retry_backoff_seconds: PositiveFloat
    ai_request_json_mode: bool
    ai_cache_enabled: bool
    ai_cache_dir: Path

    # ---- OpenRouter (key and model may be empty until you configure them)
    openrouter_base_url: AnyHttpUrl
    openrouter_api_key: OptionalSecret
    openrouter_model: OptionalStr
    openrouter_fallback_models: list[NonEmptyStr]
    openrouter_deny_data_collection: bool

    # ---- Hugging Face Inference Providers (alternative provider)
    huggingface_base_url: AnyHttpUrl
    huggingface_api_key: OptionalSecret
    huggingface_model: OptionalStr

    # ---- Groq (alternative provider)
    groq_base_url: AnyHttpUrl
    groq_api_key: OptionalSecret
    groq_model: OptionalStr
    groq_reasoning_effort: OptionalStr
    groq_chat_models: list[NonEmptyStr]

    @field_validator(
        "rules_dir",
        "storage_dir",
        "analysis_config_file",
        "plans_config_dir",
        "embedding_cache_dir",
        "prompts_dir",
        "ai_cache_dir",
    )
    @classmethod
    def _resolve_against_project_root(cls, path: Path) -> Path:
        """Relative paths in .env are relative to the repository root, not the working dir."""
        return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @model_validator(mode="after")
    def _no_response_cache_in_production(self) -> Self:
        # Cached model responses can hold text read from claim papers, and delete-case cannot
        # trace them back to a case. The cache exists only to save request limits in development.
        if self.ai_cache_enabled and self.is_production:
            msg = "AI_CACHE_ENABLED must be false when APP_ENV=production"
            raise ValueError(msg)
        return self

    @field_validator("cors_allowed_origins")
    @classmethod
    def _reject_wildcard_origin(cls, origins: list[str]) -> list[str]:
        if "*" in origins:
            msg = "CORS_ALLOWED_ORIGINS must list the frontend origin(s); '*' is not allowed"
            raise ValueError(msg)
        return origins

    @property
    def is_production(self) -> bool:
        return self.app_env is AppEnvironment.PRODUCTION

    @property
    def database_url(self) -> URL:
        """SQLAlchemy URL built from parts, so the password is never logged in a DSN string."""
        return URL.create(
            drivername=POSTGRES_DRIVER,
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
