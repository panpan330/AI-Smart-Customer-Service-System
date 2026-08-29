"""Configuration loading tests for the v0.1.0 backend skeleton."""

import pytest
from pydantic import ValidationError

from app.core import config
from app.core.config import Settings


def test_project_root_points_to_repo_root():
    assert config.PROJECT_ROOT.name == "ai-customer-service"
    assert (config.PROJECT_ROOT / ".env.example").exists()


def test_project_root_does_not_depend_on_cwd(monkeypatch):
    # 无论启动目录在哪，PROJECT_ROOT 都由文件位置回溯得到
    monkeypatch.chdir(config.PROJECT_ROOT / "backend")
    assert config.PROJECT_ROOT == config.PROJECT_ROOT


def test_env_var_overrides_dotenv(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "9.9.9-test")
    settings = Settings()
    assert settings.app_version == "9.9.9-test"


def test_defaults_match_contract(monkeypatch):
    for key in ("APP_NAME", "APP_VERSION", "HEALTHCHECK_TIMEOUT_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.app_name == "AI Customer Service"
    assert settings.app_version == "0.6.0"
    assert settings.healthcheck_timeout_seconds == 3.0


def test_argon2_defaults(monkeypatch):
    for key in (
        "ARGON2_TIME_COST",
        "ARGON2_MEMORY_COST_KIB",
        "ARGON2_PARALLELISM",
        "ARGON2_HASH_LENGTH",
        "ARGON2_SALT_LENGTH",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.argon2_time_cost == 3
    assert settings.argon2_memory_cost_kib == 65536
    assert settings.argon2_parallelism == 4
    assert settings.argon2_hash_length == 32
    assert settings.argon2_salt_length == 16


def test_argon2_params_must_be_positive():
    with pytest.raises(ValidationError):
        Settings(argon2_time_cost=0)
    with pytest.raises(ValidationError):
        Settings(argon2_memory_cost_kib=-1)


def test_jwt_defaults(monkeypatch):
    for key in (
        "JWT_ALGORITHM",
        "JWT_ACCESS_TOKEN_EXPIRE_SECONDS",
        "JWT_ISSUER",
        "JWT_AUDIENCE",
        "JWT_CLOCK_SKEW_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.jwt_algorithm == "HS256"
    assert settings.jwt_access_token_expire_seconds == 86400
    assert settings.jwt_issuer == "ai-customer-service"
    assert settings.jwt_audience == "ai-customer-service-web"
    assert settings.jwt_clock_skew_seconds == 30
    assert settings.jwt_secret_key.get_secret_value() == ""


def test_jwt_secret_is_hidden_in_repr():
    settings = Settings(jwt_secret_key="x" * 40)
    assert "x" * 40 not in str(settings)
    assert settings.jwt_secret_key.get_secret_value() == "x" * 40


def test_cors_origins_parsed_with_whitespace_and_empty_items():
    settings = Settings(cors_origins=" http://a:1 , http://b:2 ,, ")
    assert settings.cors_origin_list == ["http://a:1", "http://b:2"]


def test_cors_origins_rejects_wildcard():
    with pytest.raises(ValidationError):
        Settings(cors_origins="http://a:1,*")


def test_cors_origins_rejects_non_http_scheme():
    with pytest.raises(ValidationError):
        Settings(cors_origins="ftp://a:1")


def test_cors_origins_rejects_empty():
    with pytest.raises(ValidationError):
        Settings(cors_origins=" , ")


def test_secret_fields_are_hidden_in_repr():
    settings = Settings(mysql_password="hunter2secret", qdrant_api_key="qdrant-key-123")
    assert "hunter2secret" not in str(settings)
    assert "qdrant-key-123" not in str(settings)
    assert settings.mysql_password.get_secret_value() == "hunter2secret"


def test_embedding_dimensions_and_model_are_frozen_for_v05():
    # v0.5 冻结：维度必须 1024、模型必须 qwen3.7-text-embedding
    assert Settings(_env_file=None).embedding_dimensions == 1024
    assert Settings(_env_file=None).embedding_model == "qwen3.7-text-embedding"
    with pytest.raises(ValidationError):
        Settings(embedding_dimensions=1536)
    with pytest.raises(ValidationError):
        Settings(embedding_dimensions=0)
    with pytest.raises(ValidationError):
        Settings(embedding_model="text-embedding-3-small")


def test_unknown_env_vars_are_ignored(monkeypatch):
    # .env.example 中后续版本预留变量（如 MAX_QUESTION_LENGTH）必须被安全忽略
    monkeypatch.setenv("MAX_QUESTION_LENGTH", "500")
    monkeypatch.setenv("RRF_K", "60")
    settings = Settings(_env_file=None)
    assert settings.app_version == "0.6.0"


# ---- v0.5 embedding / chunking configuration ----

def test_embedding_defaults_match_contract(monkeypatch):
    for key in (
        "EMBEDDING_API_KEY",
        "EMBEDDING_BASE_URL",
        "EMBEDDING_MODEL",
        "EMBEDDING_DIMENSIONS",
        "EMBEDDING_BATCH_SIZE",
        "EMBEDDING_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    settings = Settings(_env_file=None)
    assert settings.embedding_model == "qwen3.7-text-embedding"
    assert settings.embedding_dimensions == 1024
    assert settings.embedding_batch_size == 20
    assert settings.embedding_timeout_seconds == 30.0
    assert settings.embedding_api_key.get_secret_value() == ""


def test_embedding_batch_size_is_limited_to_1_20():
    with pytest.raises(ValidationError):
        Settings(embedding_batch_size=0)
    with pytest.raises(ValidationError):
        Settings(embedding_batch_size=21)
    assert Settings(embedding_batch_size=1).embedding_batch_size == 1
    assert Settings(embedding_batch_size=20).embedding_batch_size == 20


def test_chunk_relation_invariants():
    # 0 <= overlap < target <= max 且 1 <= min <= target
    with pytest.raises(ValidationError):
        Settings(document_chunk_overlap_chars=500, document_chunk_target_chars=500)
    with pytest.raises(ValidationError):
        Settings(document_chunk_target_chars=800, document_chunk_max_chars=700)
    with pytest.raises(ValidationError):
        Settings(document_chunk_min_chars=600, document_chunk_target_chars=500)
    with pytest.raises(ValidationError):
        Settings(document_chunk_overlap_chars=-1)
    ok = Settings(
        document_chunk_overlap_chars=100,
        document_chunk_target_chars=500,
        document_chunk_max_chars=700,
        document_chunk_min_chars=80,
    )
    assert ok.document_chunk_overlap_chars == 100


def test_embedding_base_url_strips_trailing_slash_and_builds_endpoint():
    settings = Settings(embedding_base_url="https://example.com/api/v1/")
    assert settings.embedding_base_url == "https://example.com/api/v1"
    assert settings.embedding_endpoint_url == (
        "https://example.com/api/v1/services/embeddings/text-embedding/text-embedding"
    )


def test_embedding_base_url_rejects_non_http_scheme():
    with pytest.raises(ValidationError):
        Settings(embedding_base_url="ftp://example.com")


def test_embedding_api_key_is_secret_str():
    settings = Settings(embedding_api_key="sk-secret-123")
    assert "sk-secret-123" not in str(settings)
    assert settings.embedding_api_key.get_secret_value() == "sk-secret-123"


def test_qdrant_operation_settings():
    settings = Settings(qdrant_operation_timeout_seconds=45, qdrant_upsert_batch_size=32)
    assert settings.qdrant_operation_timeout_seconds == 45.0
    assert settings.qdrant_upsert_batch_size == 32
    with pytest.raises(ValidationError):
        Settings(qdrant_upsert_batch_size=0)


# ---- v0.6 BM25 / retrieval settings ----

def _settings(**kw) -> Settings:
    base = dict(
        embedding_api_key="sk-test",
        embedding_base_url="https://dashscope.test.invalid/api/v1",
    )
    base.update(kw)
    return Settings(_env_file=None, **base)


class TestV06RetrievalSettings:
    def test_defaults_frozen(self):
        s = _settings()
        assert s.qdrant_bm25_model == "qdrant/bm25"
        assert s.qdrant_bm25_tokenizer == "multilingual"
        assert s.qdrant_bm25_k == 1.2
        assert s.qdrant_bm25_b == 0.75
        assert s.qdrant_bm25_avg_len == 256
        assert s.dense_top_k == 20
        assert s.bm25_top_k == 20
        assert s.fused_top_k == 12
        assert s.rrf_k == 60
        assert s.embedding_query_instruct == (
            "Given a customer service question, retrieve relevant enterprise "
            "knowledge base passages."
        )

    def test_model_and_tokenizer_frozen(self):
        with pytest.raises(ValidationError):
            _settings(qdrant_bm25_model="other/bm25")
        with pytest.raises(ValidationError):
            _settings(qdrant_bm25_tokenizer="word")

    def test_bm25_parameter_bounds(self):
        with pytest.raises(ValidationError):
            _settings(qdrant_bm25_k=0)
        with pytest.raises(ValidationError):
            _settings(qdrant_bm25_b=1.5)
        with pytest.raises(ValidationError):
            _settings(qdrant_bm25_avg_len=0)

    def test_top_k_bounds(self):
        with pytest.raises(ValidationError):
            _settings(dense_top_k=0)
        with pytest.raises(ValidationError):
            _settings(bm25_top_k=101)
        with pytest.raises(ValidationError):
            _settings(fused_top_k=41, dense_top_k=20, bm25_top_k=20)
        with pytest.raises(ValidationError):
            _settings(rrf_k=0)

    def test_fused_top_k_relation_with_partial_env(self):
        s = _settings(dense_top_k=30)
        assert s.fused_top_k == 12  # 默认值仍满足约束
        with pytest.raises(ValidationError):
            _settings(bm25_top_k=5, fused_top_k=30)  # 30 > 5 + 20

    def test_query_instruct_validation(self):
        with pytest.raises(ValidationError):
            _settings(embedding_query_instruct="   ")
        with pytest.raises(ValidationError):
            _settings(embedding_query_instruct="x" * 501)
        with pytest.raises(ValidationError):
            _settings(embedding_query_instruct="secret https://example.invalid/x")
        s = _settings(embedding_query_instruct="  a query  ")
        assert s.embedding_query_instruct == "a query"
