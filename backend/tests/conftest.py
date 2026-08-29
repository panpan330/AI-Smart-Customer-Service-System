"""Shared fixtures: reset module-level singletons and config cache between tests."""

import pytest


@pytest.fixture(autouse=True)
def _reset_globals():
    from app.core import config
    from app.db import session
    from app.integrations import qdrant

    session._engine = None
    qdrant._client = None
    config.get_settings.cache_clear()
    yield
    session._engine = None
    qdrant._client = None
    config.get_settings.cache_clear()
