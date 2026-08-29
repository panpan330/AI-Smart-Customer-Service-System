"""Application settings loaded from the project root `.env` and process env.

Process environment takes precedence over the `.env` file (pydantic-settings
default behavior). The project root is derived from this file's location, so
`.env` resolution never depends on the process working directory.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
    )

    # Application
    app_name: str = "AI Customer Service"
    app_version: str = "0.4.0"
    app_env: str = "development"
    log_level: str = "INFO"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    healthcheck_timeout_seconds: float = 3.0

    # MySQL
    mysql_host: str = "127.0.0.1"
    mysql_port: int = 3306
    mysql_user: str = "ai_customer_service"
    mysql_password: SecretStr = SecretStr("")
    mysql_database: str = "ai_customer_service"

    # Qdrant
    qdrant_url: str = ""
    qdrant_api_key: SecretStr = SecretStr("")
    qdrant_collection_prefix: str = "ai_customer_service"

    # Qwen generation API
    qwen_api_key: str = ""
    qwen_base_url: str = ""
    qwen_primary_model: str = ""
    qwen_aux_model: str = ""

    # OpenAI Embedding API
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = ""
    embedding_dimensions: int | None = Field(default=None, gt=0)

    # Argon2id password hashing
    argon2_time_cost: int = Field(default=3, gt=0)
    argon2_memory_cost_kib: int = Field(default=65536, gt=0)
    argon2_parallelism: int = Field(default=4, gt=0)
    argon2_hash_length: int = Field(default=32, gt=0)
    argon2_salt_length: int = Field(default=16, gt=0)

    # JWT access tokens
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_seconds: int = Field(default=86400, gt=0)
    jwt_issuer: str = "ai-customer-service"
    jwt_audience: str = "ai-customer-service-web"
    jwt_clock_skew_seconds: int = Field(default=30, ge=0)

    # Document storage (v0.4 knowledge base)
    document_storage_root: str = "storage/documents"
    max_upload_size_mb: int = Field(default=20, ge=1, le=100)

    # Document job worker (v0.4)
    document_job_max_attempts: int = Field(default=3, ge=1, le=10)
    document_job_lease_seconds: int = Field(default=60, ge=10, le=3600)
    document_job_retry_base_seconds: int = Field(default=5, gt=0)
    document_job_retry_max_seconds: int = Field(default=300, gt=0)
    document_job_poll_interval_seconds: float = Field(default=2.0, gt=0)
    document_job_claim_limit: int = Field(default=5, ge=1, le=20)

    @field_validator("document_job_retry_max_seconds")
    @classmethod
    def _retry_max_not_below_base(cls, value: int, info: ValidationInfo) -> int:
        base = info.data.get("document_job_retry_base_seconds")
        if base is not None and value < base:
            raise ValueError(
                "DOCUMENT_JOB_RETRY_MAX_SECONDS must be >= DOCUMENT_JOB_RETRY_BASE_SECONDS"
            )
        return value

    @field_validator("cors_origins")
    @classmethod
    def _validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("CORS_ORIGINS must contain at least one origin")
        for origin in origins:
            if origin == "*":
                raise ValueError("CORS_ORIGINS must not contain '*'")
            if not origin.startswith(("http://", "https://")):
                raise ValueError(f"invalid CORS origin: {origin!r}")
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def document_storage_root_path(self) -> Path:
        """Resolve the storage root relative to the project root.

        Pure path computation only; no directory creation or IO here so
        importing Settings never touches the filesystem.
        """
        path = Path(self.document_storage_root)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path.resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
