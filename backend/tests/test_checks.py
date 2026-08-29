"""AI configuration presence/placeholder checks for the v0.1.0 backend."""

import pytest

from app.core.checks import (
    check_embedding_config,
    check_llm_config,
    is_missing_or_placeholder,
)
from app.core.config import Settings


def _settings(**kwargs) -> Settings:
    base = dict(
        qwen_api_key="sk-qwen-abc",
        qwen_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        qwen_primary_model="qwen-max",
        qwen_aux_model="qwen-turbo",
        openai_api_key="sk-openai-abc",
        openai_base_url="https://api.openai.com/v1",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=1536,
    )
    base.update(kwargs)
    return Settings(**base)


class TestPlaceholderDetection:
    def test_empty_and_whitespace_are_missing(self):
        assert is_missing_or_placeholder("")
        assert is_missing_or_placeholder("   ")

    def test_explicit_placeholder_forms(self):
        assert is_missing_or_placeholder("replace_with_key")
        assert is_missing_or_placeholder("your_api_key")
        assert is_missing_or_placeholder("change_me")
        assert is_missing_or_placeholder("changeme")
        assert is_missing_or_placeholder("<your-key>")
        assert is_missing_or_placeholder("example_value")
        assert is_missing_or_placeholder("placeholder")

    def test_placeholder_detection_is_case_insensitive_and_trims(self):
        assert is_missing_or_placeholder("  Replace_With_Key  ")

    def test_random_xxx_does_not_count_as_placeholder(self):
        assert not is_missing_or_placeholder("sk-xxxxx-real-looking-123")

    def test_real_looking_values_pass(self):
        assert not is_missing_or_placeholder("sk-qwen-real-123")
        assert not is_missing_or_placeholder("https://api.openai.com/v1")


class TestLlmConfigCheck:
    async def test_complete_config_passes(self):
        await check_llm_config(_settings())

    async def test_missing_api_key_fails(self):
        with pytest.raises(ValueError):
            await check_llm_config(_settings(qwen_api_key=""))

    async def test_placeholder_base_url_fails(self):
        with pytest.raises(ValueError):
            await check_llm_config(
                _settings(qwen_base_url="replace_with_qwen_compatible_api_base_url")
            )

    async def test_placeholder_primary_model_fails(self):
        with pytest.raises(ValueError):
            await check_llm_config(
                _settings(qwen_primary_model="replace_after_model_selection")
            )

    async def test_placeholder_aux_model_fails(self):
        with pytest.raises(ValueError):
            await check_llm_config(_settings(qwen_aux_model="replace_after_model_selection"))


class TestEmbeddingConfigCheck:
    async def test_complete_config_passes(self):
        await check_embedding_config(_settings())

    async def test_missing_api_key_fails(self):
        with pytest.raises(ValueError):
            await check_embedding_config(_settings(openai_api_key=""))

    async def test_missing_base_url_fails(self):
        with pytest.raises(ValueError):
            await check_embedding_config(_settings(openai_base_url=""))

    async def test_placeholder_model_fails(self):
        with pytest.raises(ValueError):
            await check_embedding_config(
                _settings(embedding_model="replace_after_model_selection")
            )

    async def test_missing_dimensions_fails(self):
        with pytest.raises(ValueError):
            await check_embedding_config(_settings(embedding_dimensions=None))

    async def test_two_groups_are_independent(self):
        # llm 完整、embedding 缺维度时，embedding 检查失败但 llm 检查通过
        broken = _settings(embedding_dimensions=None)
        await check_llm_config(broken)
        with pytest.raises(ValueError):
            await check_embedding_config(broken)
