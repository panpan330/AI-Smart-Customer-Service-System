"""Async Qdrant client and read-only connectivity probe.

The client is created lazily and uses REST/HTTP only (`prefer_grpc=False`),
matching the project Qdrant deployment which exposes only the HTTP port.
Probing calls `get_collections()` and never creates or writes data.
"""

from qdrant_client import AsyncQdrantClient

from app.core.config import Settings

_client: AsyncQdrantClient | None = None


def get_qdrant_client(settings: Settings) -> AsyncQdrantClient:
    global _client
    if _client is None:
        _client = AsyncQdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key.get_secret_value() or None,
            timeout=settings.healthcheck_timeout_seconds,  # type: ignore[arg-type]  # qdrant-client 标注为 int，httpx 实际接受 float
            prefer_grpc=False,
        )
    return _client


async def close_qdrant_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


async def check_qdrant(settings: Settings) -> None:
    """List collections as a lightweight read-only probe. Raises on failure."""
    client = get_qdrant_client(settings)
    await client.get_collections()
