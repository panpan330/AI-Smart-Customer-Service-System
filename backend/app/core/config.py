"""Application settings loaded from the project root `.env` and process env.

Process environment takes precedence over the `.env` file (pydantic-settings
default behavior). The project root is derived from this file's location, so
`.env` resolution never depends on the process working directory.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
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
    app_version: str = "0.3.0"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
