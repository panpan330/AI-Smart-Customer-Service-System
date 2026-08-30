"""On-disk OCR cache (v1.5).

The cache key is a SHA-256 over the document content hash, the 1-based page
number, the OCR engine, its frozen version, the language, and a configuration
signature (image-side / pixel limits, resolution, timeout). Repeated or retried
indexing of an unchanged page therefore reuses the stored text instead of
re-invoking the engine. Files are stored under the configured (git-ignored)
``ocr_cache_dir`` as ``<hash>.json``; the file name never leaks paths.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

from app.ai.parsing.ocr.base import OcrResult

_LOCK = threading.Lock()


class OcrCache:
    def __init__(self, cache_dir: str) -> None:
        self._dir = Path(cache_dir)

    @property
    def directory(self) -> Path:
        return self._dir

    @staticmethod
    def cache_key(
        *,
        content_hash: str,
        page_no: int,
        engine: str,
        engine_version: str,
        lang: str,
        config_signature: str,
    ) -> str:
        raw = "\0".join(
            [content_hash, str(page_no), engine, engine_version, lang, config_signature]
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(
        self,
        *,
        content_hash: str,
        page_no: int,
        engine: str,
        engine_version: str,
        lang: str,
        config_signature: str,
    ) -> OcrResult | None:
        key = self.cache_key(
            content_hash=content_hash,
            page_no=page_no,
            engine=engine,
            engine_version=engine_version,
            lang=lang,
            config_signature=config_signature,
        )
        path = self._dir / f"{key}.json"
        if not path.exists():
            return None
        try:
            with _LOCK:
                data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return OcrResult(
            text=data.get("text", ""),
            confidence=data.get("confidence"),
            engine=data.get("engine", engine),
            engine_version=data.get("engine_version", engine_version),
            lang=data.get("lang", lang),
        )

    def put(
        self,
        *,
        content_hash: str,
        page_no: int,
        result: OcrResult,
        config_signature: str,
    ) -> None:
        key = self.cache_key(
            content_hash=content_hash,
            page_no=page_no,
            engine=result.engine,
            engine_version=result.engine_version,
            lang=result.lang,
            config_signature=config_signature,
        )
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"{key}.json"
        tmp = self._dir / f"{key}.tmp"
        payload = {
            "content_hash": content_hash,
            "text": result.text,
            "confidence": result.confidence,
            "engine": result.engine,
            "engine_version": result.engine_version,
            "lang": result.lang,
        }
        with _LOCK:
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)

    def delete_by_content_hash(self, content_hash: str) -> int:
        """Precisely remove every cache file belonging to one content hash.

        Only ``*.json`` files under the cache dir are inspected; each is parsed
        and matching ``content_hash`` values are removed by exact ``unlink``
        (never a broad/recursive delete). Missing or already-absent files make
        the call idempotent; it never touches other documents' cache entries.
        Returns the number of files removed.
        """
        if not self._dir.exists():
            return 0
        removed = 0
        with _LOCK:
            for path in self._dir.glob("*.json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if data.get("content_hash") == content_hash:
                    try:
                        path.unlink()
                        removed += 1
                    except OSError:
                        continue
        return removed
