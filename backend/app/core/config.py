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
    app_version: str = "1.5.0"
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
    qdrant_operation_timeout_seconds: float = Field(default=30.0, gt=0)
    qdrant_upsert_batch_size: int = Field(default=64, ge=1, le=1024)

    # Qdrant native BM25 sparse indexing (frozen for v0.6)
    qdrant_bm25_model: str = "qdrant/bm25"
    qdrant_bm25_tokenizer: str = "multilingual"
    qdrant_bm25_k: float = Field(default=1.2, gt=0)
    qdrant_bm25_b: float = Field(default=0.75, ge=0, le=1)
    qdrant_bm25_avg_len: int = Field(default=256, gt=0)

    # Query-role Dense embedding (frozen for v0.6)
    embedding_query_instruct: str = (
        "Given a customer service question, retrieve relevant enterprise "
        "knowledge base passages."
    )

    # Hybrid retrieval (frozen for v0.6; tuned by evaluation in later versions)
    dense_top_k: int = Field(default=20, gt=0, le=100)
    bm25_top_k: int = Field(default=20, gt=0, le=100)
    fused_top_k: int = Field(default=12, gt=0, le=100)
    rrf_k: int = Field(default=60, gt=0)

    # Qwen generation API (frozen for v0.7: qwen3.7-max via Beijing region)
    qwen_api_key: SecretStr = SecretStr("")
    qwen_base_url: str = ""
    qwen_primary_model: str = "qwen3.7-max"
    qwen_aux_model: str = "qwen3.7-flash-2026-07-15"
    qwen_connect_timeout_seconds: float = Field(default=5.0, gt=0)
    qwen_read_timeout_seconds: float = Field(default=90.0, gt=0)
    qwen_max_output_tokens: int = Field(default=800, gt=0)
    qwen_temperature: float = Field(default=0.1, ge=0, le=1)

    # RAG evidence gate (frozen for v0.7)
    rag_dense_min_score: float = Field(default=0.35, ge=0, le=1)
    rag_lexical_anchor_coverage: float = Field(default=0.40, ge=0, le=1)
    final_evidence_top_k: int = Field(default=6, ge=1, le=12)
    final_evidence_per_document: int = Field(default=3, ge=1, le=12)
    sse_heartbeat_seconds: float = Field(default=15.0, gt=0)
    rag_sentence_buffer_max_chars: int = Field(default=600, ge=100, le=2000)

    # v1.4 Evidence Guard Pipeline
    evidence_guard_enabled: bool = True
    evidence_budget_chars: int = Field(default=6000, ge=500, le=50000)
    guard_verify_enabled: bool = True
    guard_verify_max_corrections: int = Field(default=1, ge=0, le=2)
    answer_run_stale_seconds: int = Field(default=180, gt=0)

    # Question limits (v0.7 effective)
    max_question_length: int = Field(default=500, ge=1, le=5000)

    # Multi-turn context (v0.8)
    history_max_turns: int = Field(default=4, ge=0, le=20)
    history_token_budget: int = Field(default=800, gt=0)

    # Query rewrite (v0.8, hybrid; uses QWEN_AUX_MODEL)
    rewrite_enabled: bool = True
    rewrite_max_output_tokens: int = Field(default=160, ge=1, le=1000)
    rewrite_temperature: float = Field(default=0.0, ge=0, le=1)

    # Intent detection + follow-up rewrite (v1.1; a single extra QWEN_AUX_MODEL
    # call per new question, sharing the rewrite token/temperature budget).
    intent_enabled: bool = True

    # Daily question quota (v0.8, Asia/Shanghai boundary)
    daily_question_limit: int = Field(default=100, gt=0)
    daily_quota_timezone: str = "Asia/Shanghai"

    # Bounded retry (v0.8; total attempts = qwen_max_retries + 1)
    qwen_max_retries: int = Field(default=1, ge=0, le=5)
    qwen_retry_base_seconds: float = Field(default=1.0, ge=0)
    qwen_retry_max_seconds: float = Field(default=4.0, gt=0)
    retrieval_max_retries: int = Field(default=1, ge=0, le=5)

    # DashScope Dense Embedding API (frozen for v0.5)
    embedding_api_key: SecretStr = SecretStr("")
    embedding_base_url: str = ""
    embedding_model: str = "qwen3.7-text-embedding"
    embedding_dimensions: int = Field(default=1024, ge=1)
    embedding_batch_size: int = Field(default=20, ge=1, le=20)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0)

    # Structure-aware chunking (frozen for v0.5)
    document_chunk_target_chars: int = Field(default=500, gt=0)
    document_chunk_max_chars: int = Field(default=700, gt=0)
    document_chunk_min_chars: int = Field(default=80, gt=0)
    document_chunk_overlap_chars: int = Field(default=100, ge=0)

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

    # OCR (v1.5 scanned PDF) -- RapidOCR offline engine, worker thread pool.
    # Enabled only for PDF pages that yield no native text; TXT/MD/text-PDF
    # never initialize or call the OCR engine.
    ocr_enabled: bool = Field(default=True)
    ocr_engine: str = "rapidocr"
    ocr_engine_version: str = "3.9.2"
    ocr_lang: str = "ch"
    ocr_max_pages: int = Field(default=100, ge=1, le=1000)
    ocr_max_image_side: int = Field(default=4000, ge=200, le=12000)
    ocr_max_image_pixels: int = Field(default=4000000, ge=100000, le=25000000)
    ocr_dpi: int = Field(default=200, ge=96, le=600)
    ocr_worker_threads: int = Field(default=2, ge=1, le=8)
    ocr_timeout_seconds: float = Field(default=30.0, gt=0)
    ocr_cache_dir: str = "storage/ocr_cache"
    # Below this average recognition confidence a page is treated as low
    # quality ("OCR_LOW_QUALITY") rather than a hard failure.
    ocr_min_confidence: float = Field(default=0.4, ge=0.0, le=1.0)
    ocr_model_base: str = ""  # optional bundled override; empty = rapidocr builtin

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

    @field_validator(
        "document_chunk_target_chars",
        "document_chunk_max_chars",
        "document_chunk_min_chars",
        "document_chunk_overlap_chars",
    )
    @classmethod
    def _validate_chunk_relation(
        cls, value: int, info: ValidationInfo
    ) -> int:
        def field_value(name: str) -> int:
            if info.field_name == name:
                return value
            found = info.data.get(name)
            if found is None:
                found = cls.model_fields[name].default
            return int(found)

        overlap = field_value("document_chunk_overlap_chars")
        target = field_value("document_chunk_target_chars")
        maximum = field_value("document_chunk_max_chars")
        minimum = field_value("document_chunk_min_chars")
        if not (0 <= overlap < target <= maximum and 1 <= minimum <= target):
            raise ValueError(
                "chunk sizes must satisfy 0 <= overlap < target <= max and 1 <= min <= target"
            )
        return value

    @field_validator("embedding_model")
    @classmethod
    def _validate_embedding_model(cls, value: str) -> str:
        if value != "qwen3.7-text-embedding":
            raise ValueError("v0.5 freezes EMBEDDING_MODEL to qwen3.7-text-embedding")
        return value

    @field_validator("embedding_dimensions")
    @classmethod
    def _validate_embedding_dimensions(cls, value: int) -> int:
        if value != 1024:
            raise ValueError("v0.5 freezes EMBEDDING_DIMENSIONS to 1024")
        return value

    @field_validator("qdrant_bm25_model")
    @classmethod
    def _validate_bm25_model(cls, value: str) -> str:
        if value != "qdrant/bm25":
            raise ValueError("v0.6 freezes QDRANT_BM25_MODEL to qdrant/bm25")
        return value

    @field_validator("qdrant_bm25_tokenizer")
    @classmethod
    def _validate_bm25_tokenizer(cls, value: str) -> str:
        if value != "multilingual":
            raise ValueError("v0.6 freezes QDRANT_BM25_TOKENIZER to multilingual")
        return value

    @field_validator("embedding_query_instruct")
    @classmethod
    def _validate_query_instruct(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("EMBEDDING_QUERY_INSTRUCT must not be empty")
        if len(cleaned) > 500:
            raise ValueError("EMBEDDING_QUERY_INSTRUCT is too long")
        if "://" in cleaned:
            raise ValueError("EMBEDDING_QUERY_INSTRUCT must not contain URLs")
        return cleaned

    @field_validator("dense_top_k", "bm25_top_k", "fused_top_k")
    @classmethod
    def _validate_top_k(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("Top-K 必须为正数")
        if value > 100:
            raise ValueError("Top-K 不得超过 100")
        return value

    @field_validator("rrf_k")
    @classmethod
    def _validate_rrf_k(cls, value: int) -> int:
        if value <= 0:
            raise ValueError("RRF_K 必须为正数")
        return value

    @field_validator("fused_top_k")
    @classmethod
    def _validate_fused_top_k(
        cls, value: int, info: ValidationInfo
    ) -> int:
        def field_value(name: str) -> int:
            if info.field_name == name:
                return value
            found = info.data.get(name)
            if found is None:
                found = cls.model_fields[name].default
            return int(found)

        dense = field_value("dense_top_k")
        bm25 = field_value("bm25_top_k")
        if value > dense + bm25:
            raise ValueError(
                "FUSED_TOP_K must be <= DENSE_TOP_K + BM25_TOP_K"
            )
        return value

    @field_validator("embedding_base_url")
    @classmethod
    def _validate_embedding_base_url(cls, value: str) -> str:
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("EMBEDDING_BASE_URL must start with http:// or https://")
        return value.rstrip("/")

    @field_validator("qwen_base_url")
    @classmethod
    def _validate_qwen_base_url(cls, value: str) -> str:
        if value and not value.startswith(("http://", "https://")):
            raise ValueError("QWEN_BASE_URL must start with http:// or https://")
        return value.rstrip("/")

    @field_validator("final_evidence_per_document")
    @classmethod
    def _per_document_not_above_total(
        cls, value: int, info: ValidationInfo
    ) -> int:
        total = info.data.get("final_evidence_top_k")
        if total is not None and value > total:
            raise ValueError(
                "FINAL_EVIDENCE_PER_DOCUMENT must be <= FINAL_EVIDENCE_TOP_K"
            )
        return value

    @field_validator("final_evidence_top_k")
    @classmethod
    def _evidence_top_k_not_above_fused(
        cls, value: int, info: ValidationInfo
    ) -> int:
        fused = info.data.get("fused_top_k")
        if fused is not None and value > fused:
            raise ValueError("FINAL_EVIDENCE_TOP_K must be <= FUSED_TOP_K")
        return value

    @field_validator("answer_run_stale_seconds")
    @classmethod
    def _stale_above_read_timeout(
        cls, value: int, info: ValidationInfo
    ) -> int:
        timeout = info.data.get("qwen_read_timeout_seconds")
        if timeout is not None and value <= timeout:
            raise ValueError(
                "ANSWER_RUN_STALE_SECONDS must be > QWEN_READ_TIMEOUT_SECONDS"
            )
        return value

    @field_validator("daily_quota_timezone")
    @classmethod
    def _validate_quota_tz(cls, value: str) -> str:
        # 本项目仅支持 Asia/Shanghai（固定 UTC+8，无夏令时）。Windows 环境无
        # tzdata，zoneinfo 无法解析 IANA 时区，故用固定偏移并在此限定取值。
        if value != "Asia/Shanghai":
            raise ValueError(
                "DAILY_QUOTA_TIMEZONE must be 'Asia/Shanghai' (fixed UTC+8)"
            )
        return value

    @field_validator("qwen_retry_max_seconds")
    @classmethod
    def _qwen_retry_max_not_below_base(
        cls, value: float, info: ValidationInfo
    ) -> float:
        base = info.data.get("qwen_retry_base_seconds")
        if base is not None and value < base:
            raise ValueError(
                "QWEN_RETRY_MAX_SECONDS must be >= QWEN_RETRY_BASE_SECONDS"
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
    def embedding_endpoint_url(self) -> str:
        """Fixed DashScope service path appended to the user-provided base URL.

        Users never configure the service path themselves; only the region
        workspace base URL goes into `EMBEDDING_BASE_URL`.
        """
        base = self.embedding_base_url.rstrip("/")
        return f"{base}/services/embeddings/text-embedding/text-embedding"

    @property
    def qwen_chat_completions_url(self) -> str:
        """OpenAI-compatible chat completions endpoint from the `/v1` base URL."""
        base = self.qwen_base_url.rstrip("/")
        return f"{base}/chat/completions"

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
