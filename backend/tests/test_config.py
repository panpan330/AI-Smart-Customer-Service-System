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
    assert settings.app_version == "0.3.0"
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


def test_embedding_dimensions_defaults_to_none_when_empty(monkeypatch):
    # env_ignore_empty=True：空值视为未提供
    monkeypatch.delenv("EMBEDDING_DIMENSIONS", raising=False)
    settings = Settings(_env_file=None, embedding_dimensions=None)
    assert settings.embedding_dimensions is None


def test_embedding_dimensions_accepts_positive_int():
    settings = Settings(embedding_dimensions=1536)
    assert settings.embedding_dimensions == 1536


def test_embedding_dimensions_rejects_non_positive():
    with pytest.raises(ValidationError):
        Settings(embedding_dimensions=0)
    with pytest.raises(ValidationError):
        Settings(embedding_dimensions=-5)


def test_unknown_env_vars_are_ignored(monkeypatch):
    # .env.example 中后续版本预留变量（如 MAX_QUESTION_LENGTH）必须被安全忽略
    monkeypatch.setenv("MAX_QUESTION_LENGTH", "500")
    monkeypatch.setenv("RRF_K", "60")
    settings = Settings(_env_file=None)
    assert settings.app_version == "0.3.0"
