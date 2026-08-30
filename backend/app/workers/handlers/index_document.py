"""Real INDEX handler (v0.5/v0.6): read -> parse -> chunk -> embed -> hybrid upsert.

The handler performs all EXTERNAL steps (file read, DashScope embedding,
Qdrant upsert) and returns structured results; the worker's final MySQL
transaction persists chunks and advances the document afterwards. Stable
chunk/point IDs make every retry idempotent. Each point is upserted once with
both representations: the named Dense vector `dense` (DashScope document
role) and the named Sparse vector `bm25` as a `qdrant/bm25` Document passed
through to the server — the same frozen options constructor is used for
documents and queries so the two can never drift. On a permanent Qdrant
failure after a partial batch, the handler compensates with a precise
document_id + index_version_id filter delete inside the version collection
before failing.

Lease safety: a wall-clock `LeaseHeartbeat` task renews the job lease every
`lease_seconds / 4` seconds during the whole external phase — including inside
a single slow Embedding/Qdrant call. Once the heartbeat reports ownership
loss, no new batch is started and the handler aborts; the worker's final
re-lock is the hard fence that can never write READY/SUCCEEDED without the
lease.
"""

import asyncio
import hashlib
import logging
from typing import Any

from qdrant_client.models import PointStruct

from app.ai.indexing.config import (
    DENSE_VECTOR_NAME,
    PARSER_VERSION,
    SPARSE_VECTOR_NAME,
    bm25_document,
)
from app.ai.indexing.pipeline import (
    SOURCE_TYPE_BY_EXTENSION,
    ChunkPipelineError,
    ParsedChunk,
    build_chunks,
)
from app.ai.parsing.ocr import OcrCache, OcrService, RapidOcrEngine
from app.ai.providers.embedding import (
    DashScopeEmbeddingProvider,
    EmbeddingError,
)
from app.ai.providers.vector_store import (
    QdrantIndexError,
    QdrantVectorStore,
    build_point_payload,
)
from app.core.config import Settings
from app.db.models.document import Document
from app.db.models.document_job import DocumentJob
from app.db.models.user import utc_now
from app.storage.local_document_storage import (
    LocalDocumentStorage,
    StorageValidationError,
)
from app.workers.handlers.base import (
    HandlerResult,
    PermanentJobError,
    RetryableJobError,
)
from app.workers.heartbeat import LeaseHeartbeat

logger = logging.getLogger(__name__)


class IndexDocumentHandler:
    operation = "INDEX"

    def __init__(
        self,
        *,
        storage: LocalDocumentStorage,
        settings: Settings,
        embedding_provider: DashScopeEmbeddingProvider,
        vector_store: QdrantVectorStore,
        config_hash: str,
        heartbeat_interval: float | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._embedding = embedding_provider
        self._store = vector_store
        self._config_hash = config_hash
        # 心跳间隔 <= lease/3 且留出安全余量：固定用 lease/4；测试可注入更短值
        self._heartbeat_interval = (
            heartbeat_interval
            if heartbeat_interval is not None
            else settings.document_job_lease_seconds / 4.0
        )

    async def handle(
        self,
        job: DocumentJob,
        document: Document,
        ctx: Any,
    ) -> HandlerResult:
        renew = ctx.get("renew_lease")
        heartbeat = LeaseHeartbeat(
            renew if callable(renew) else _never_renew,
            self._heartbeat_interval,
        )
        await heartbeat.start()
        try:
            # 1. 精确读取源文件（root 边界保护、受限大小）
            raw_bytes = await self._read_source(document)
            await self._check_ownership(ctx, heartbeat)

            # 2. 解析、清洗、切块（确定性；解析/切块失败为永久 PARSE/CHUNK，
            #    OCR 可重试错误按 retryable 分流）。OCR 只在 PDF 且开启时注入，
            #    且仅在存在无文本页时才真正加载/调用引擎。
            source_type = SOURCE_TYPE_BY_EXTENSION.get(document.file_extension, "txt")
            ocr = (
                self._build_ocr()
                if source_type == "pdf" and self._settings.ocr_enabled
                else None
            )
            try:
                chunks = await asyncio.to_thread(
                    build_chunks,
                    document_id=document.id,
                    raw_bytes=raw_bytes,
                    source_type=source_type,
                    config_hash=self._config_hash,
                    chunk_target=self._settings.document_chunk_target_chars,
                    chunk_max=self._settings.document_chunk_max_chars,
                    chunk_min=self._settings.document_chunk_min_chars,
                    chunk_overlap=self._settings.document_chunk_overlap_chars,
                    ocr=ocr,
                )
            except ChunkPipelineError as exc:
                if exc.retryable:
                    raise RetryableJobError(
                        exc.code, exc.safe_message, stage=exc.stage
                    ) from exc
                raise PermanentJobError(exc.code, exc.safe_message, stage=exc.stage) from exc
            await self._check_ownership(ctx, heartbeat)

            # 3. 批量真实 Embedding（分批、按序；批前心跳检查）
            vectors = await self._embed_all(chunks, ctx, heartbeat)

            # 4. Qdrant 幂等 upsert（稳定 Point ID；批前心跳检查）
            await self._upsert_all(
                chunks, vectors, document, job.target_index_version_id, ctx, heartbeat
            )

            await self._check_ownership(ctx, heartbeat)
            return HandlerResult(
                index_version_id=job.target_index_version_id,
                chunk_count=len(chunks),
                parser_version=PARSER_VERSION,
                indexed_at=utc_now(),
                chunks=tuple(chunks),
            )
        finally:
            await heartbeat.stop()

    # ---- steps ----

    def _build_ocr(self) -> OcrService:
        s = self._settings
        return OcrService(
            engine=RapidOcrEngine.instance(),
            cache=OcrCache(s.ocr_cache_dir),
            lang=s.ocr_lang,
            max_pages=s.ocr_max_pages,
            max_image_side=s.ocr_max_image_side,
            max_image_pixels=s.ocr_max_image_pixels,
            dpi=s.ocr_dpi,
            worker_threads=s.ocr_worker_threads,
            timeout_seconds=s.ocr_timeout_seconds,
            config_signature=self._ocr_config_signature(),
        )

    def _ocr_config_signature(self) -> str:
        s = self._settings
        raw = "\0".join(
            [
                s.ocr_engine,
                s.ocr_engine_version,
                s.ocr_lang,
                str(s.ocr_max_image_side),
                str(s.ocr_max_image_pixels),
                str(s.ocr_dpi),
                str(s.ocr_timeout_seconds),
                str(s.ocr_min_confidence),
            ]
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    async def _read_source(self, document: Document) -> bytes:
        try:
            return await self._storage.read_bytes(
                document.storage_key, self._settings.max_upload_size_mb * 1024 * 1024
            )
        except StorageValidationError as exc:
            code = exc.code
            if code in ("STORAGE_IO_ERROR", "FILE_TOO_LARGE"):
                raise RetryableJobError(code, "源文件读取暂时失败", stage="PARSE") from exc
            raise PermanentJobError(code, "源文件不可用", stage="PARSE") from exc

    async def _embed_all(
        self,
        chunks: list[ParsedChunk],
        ctx: Any,
        heartbeat: LeaseHeartbeat,
    ) -> list[list[float]]:
        vectors: list[list[float]] = []
        batch_size = self._settings.embedding_batch_size
        for start in range(0, len(chunks), batch_size):
            self._ensure_heartbeat(heartbeat)
            batch = chunks[start : start + batch_size]
            texts = [chunk.content for chunk in batch]
            try:
                batch_vectors, _usage = await self._embedding.embed_batch(texts)
            except EmbeddingError as exc:
                if exc.retryable:
                    raise RetryableJobError(
                        exc.code, exc.safe_message, stage="EMBED"
                    ) from exc
                raise PermanentJobError(
                    exc.code, exc.safe_message, stage="EMBED"
                ) from exc
            vectors.extend(list(vector) for vector in batch_vectors)
        return vectors

    async def _upsert_all(
        self,
        chunks: list[ParsedChunk],
        vectors: list[list[float]],
        document: Document,
        index_version_id: str | None,
        ctx: Any,
        heartbeat: LeaseHeartbeat,
    ) -> None:
        points = [
            PointStruct(
                id=chunk.id,
                vector={
                    DENSE_VECTOR_NAME: vectors[index],
                    SPARSE_VECTOR_NAME: bm25_document(chunk.content, self._settings),
                },
                payload=build_point_payload(
                    chunk,
                    document_id=document.id,
                    knowledge_base_id=document.knowledge_base_id,
                    document_name=document.original_name,
                    index_version_id=index_version_id or "",
                ),
            )
            for index, chunk in enumerate(chunks)
        ]
        # 按 upsert 批次逐批写入，批前检查心跳（不再依赖批次完成来续租）
        batch_size = self._settings.qdrant_upsert_batch_size
        for start in range(0, len(points), batch_size):
            self._ensure_heartbeat(heartbeat)
            batch = points[start : start + batch_size]
            try:
                await self._store.upsert_points(batch)
            except QdrantIndexError as exc:
                if exc.retryable:
                    raise RetryableJobError(
                        exc.code, exc.safe_message, stage="INDEX"
                    ) from exc
                # 永久失败：终态前精确补偿清理本文档本版本已写 Point（不影响旧版本）
                try:
                    await self._store.delete_document_points(
                        document.id, index_version_id=index_version_id
                    )
                except QdrantIndexError:
                    logger.warning(
                        "index compensation failed: document_id=%s", document.id
                    )
                raise PermanentJobError(
                    exc.code, exc.safe_message, stage="INDEX"
                ) from exc

    # ---- lease checks ----

    @staticmethod
    def _ensure_heartbeat(heartbeat: LeaseHeartbeat) -> None:
        """Cheap per-batch check: never start a new batch after ownership loss."""
        if heartbeat.lost:
            raise RetryableJobError("LEASE_LOST", "任务租约已失效", stage="INDEX")

    async def _check_ownership(
        self, ctx: Any, heartbeat: LeaseHeartbeat
    ) -> None:
        """Coarse phase-boundary check: heartbeat state + explicit owner probe."""
        self._ensure_heartbeat(heartbeat)
        check = ctx.get("check_owner")
        if callable(check) and not await check():
            raise RetryableJobError("LEASE_LOST", "任务租约已失效", stage="INDEX")


async def _never_renew() -> bool:
    return False
