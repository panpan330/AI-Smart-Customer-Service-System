"""Controlled local document storage for v0.4.

Streaming writes in 64 KiB chunks (never load a whole upload into memory),
deterministic text sniffing (magic signatures / NUL / control-byte ratio),
atomic os.replace commits, and safe exact-file deletes confined to the
storage root. All blocking file IO is offloaded via anyio threads so the
FastAPI event loop and worker loop never stall on large files.
"""

import hashlib
import os
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import anyio

from app.core.config import PROJECT_ROOT

CHUNK_SIZE = 64 * 1024
SNIFF_SAMPLE_BYTES = 64 * 1024
ALLOWED_EXTENSIONS = frozenset({".txt", ".md", ".pdf"})
MIME_BY_EXT = {".txt": "text/plain", ".md": "text/markdown", ".pdf": "application/pdf"}
MAX_STORAGE_KEY_LENGTH = 512
_MAX_DISPLAY_NAME = 255
_CONTROL_RATIO_LIMIT = 0.05
_PDF_MAGIC = b"%PDF-"

# 确定性已知二进制签名（覆盖指令列出的 PDF/ZIP/PNG/JPEG/GIF/PE/ELF）
_BINARY_SIGNATURES = (
    b"%PDF-",
    b"PK\x03\x04",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"MZ",
    b"\x7fELF",
)


class StorageValidationError(Exception):
    """Raised by the storage layer; the service maps it to a safe API error."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class FileTooLargeError(StorageValidationError):
    def __init__(self) -> None:
        super().__init__("FILE_TOO_LARGE", "文件大小超过限制")


class UnsupportedContentError(StorageValidationError):
    def __init__(self) -> None:
        super().__init__("UNSUPPORTED_FILE_TYPE", "不支持的文件内容")


class EmptyFileError(StorageValidationError):
    def __init__(self) -> None:
        super().__init__("VALIDATION_ERROR", "文件内容为空")


@dataclass
class ReceivedUpload:
    temp_path: Path
    file_size: int
    content_hash: str


def sanitize_display_name(raw: str, extension: str) -> str:
    """Keep only the final path segment, strip C0/DEL controls, cap at 255 chars.

    The display name never participates in disk path construction.
    """
    base = raw.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if ord(ch) >= 32 and ch != "\x7f")
    base = base.strip()
    if not base:
        return f"document{extension}"
    lower = base.lower()
    if lower.endswith(extension):
        stem = base[: -len(extension)]
        return stem[: _MAX_DISPLAY_NAME - len(extension)] + extension
    stem = base[: _MAX_DISPLAY_NAME - len(extension)]
    return stem + extension


def storage_key_for(knowledge_base_id: str, document_id: str, extension: str) -> str:
    """System-owned relative storage key; no user input participates."""
    return f"{knowledge_base_id}/{document_id}/{document_id}{extension}"


def _is_binary_signature(sample: bytes) -> bool:
    return any(sample.startswith(sig) for sig in _BINARY_SIGNATURES)


def _is_pdf_under_sniff(header: bytes) -> bool:
    """Return True while the header may still become a valid PDF magic.

    PdfReader content is binary, so deterministic sniffing must accept the
    ``%PDF-`` magic that the generic text sniffing would otherwise reject.
    A header that reaches the sniff sample size without starting with
    ``%PDF-`` is treated as an unsupported content type.
    """
    if len(header) < len(_PDF_MAGIC):
        return True  # still collecting; defer the decision
    return header.startswith(_PDF_MAGIC)


def _count_forbidden_control_bytes(data: bytes) -> int:
    """Count C0 (0x00-0x1F) + DEL (0x7F), excluding TAB/LF/CR."""
    forbidden = 0
    for byte in data:
        if byte == 0x09 or byte == 0x0A or byte == 0x0D:
            continue
        if byte < 0x20 or byte == 0x7F:
            forbidden += 1
    return forbidden


class LocalDocumentStorage:
    def __init__(self, root: Path) -> None:
        resolved = root.resolve()
        self._validate_root(resolved)
        self._root = resolved

    @staticmethod
    def _validate_root(resolved: Path) -> None:
        if resolved == resolved.parent:  # 文件系统根
            raise ValueError("storage root must not be the filesystem root")
        home = Path.home().resolve()
        if resolved == home:
            raise ValueError("storage root must not be the user home directory")
        if resolved == PROJECT_ROOT.resolve():
            raise ValueError("storage root must not be the project root")

    @property
    def root(self) -> Path:
        return self._root

    def resolve_key(self, storage_key: str) -> Path:
        """Resolve a relative storage key and verify it stays inside the root."""
        key_path = Path(storage_key)
        if (
            len(storage_key) > MAX_STORAGE_KEY_LENGTH
            or key_path.is_absolute()
            or ".." in key_path.parts
        ):
            raise StorageValidationError("INVALID_STORAGE_KEY", "非法的存储键")
        candidate = (self._root / key_path).resolve()
        try:
            candidate.relative_to(self._root)
        except ValueError as exc:
            raise StorageValidationError(
                "INVALID_STORAGE_KEY", "非法的存储键"
            ) from exc
        return candidate

    def temp_dir(self) -> Path:
        return self._root / ".tmp"

    async def receive(
        self,
        chunks: AsyncIterator[bytes],
        max_bytes: int,
        *,
        extension: str = "",
    ) -> ReceivedUpload:
        """Stream chunks into a controlled temp file while sniffing/hashing.

        ``extension`` (a normalized lower-case dotted suffix, e.g. ``".pdf"``)
        selects the deterministic sniffing rule: PDF binaries accept the
        ``%PDF-`` magic and skip the binary-signature / NUL / control-byte
        rejections that apply to the text formats. Returns the temp path plus
        size/hash; the caller commits via `commit` or cleans up via
        `cleanup_temp`.
        """
        is_pdf = extension == ".pdf"
        temp_dir = self.temp_dir()
        temp_path = temp_dir / f"up-{uuid.uuid4().hex}.tmp"

        def _ensure_temp_dir() -> None:
            temp_dir.mkdir(parents=True, exist_ok=True)

        await anyio.to_thread.run_sync(_ensure_temp_dir)

        digest = hashlib.sha256()
        total = 0
        header = bytearray()
        control_total = 0
        sniff_complete = False

        try:
            async with await anyio.open_file(temp_path, "wb") as handle:
                async for chunk in chunks:
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > max_bytes:
                        raise FileTooLargeError()
                    if len(header) < SNIFF_SAMPLE_BYTES:
                        remaining = SNIFF_SAMPLE_BYTES - len(header)
                        header.extend(chunk[:remaining])
                        if is_pdf:
                            if not sniff_complete and not _is_pdf_under_sniff(bytes(header)):
                                raise UnsupportedContentError()
                            if len(header) >= SNIFF_SAMPLE_BYTES:
                                sniff_complete = True
                        elif _is_binary_signature(bytes(header)):
                            raise UnsupportedContentError()
                    if is_pdf:
                        # PDF 为合法二进制：跳过 NUL/控制字节拒绝
                        pass
                    else:
                        if b"\x00" in chunk:
                            raise UnsupportedContentError()
                        control_total += _count_forbidden_control_bytes(chunk)
                    digest.update(chunk)
                    await handle.write(chunk)
        except BaseException:
            # 取消/未预期：清理本次临时文件后重新抛出，不留下半成品
            await self.cleanup_temp(temp_path)
            raise

        if total == 0:
            await self.cleanup_temp(temp_path)
            raise EmptyFileError()
        if control_total / total > _CONTROL_RATIO_LIMIT:
            await self.cleanup_temp(temp_path)
            raise UnsupportedContentError()

        return ReceivedUpload(
            temp_path=temp_path,
            file_size=total,
            content_hash=digest.hexdigest(),
        )

    async def commit(self, temp_path: Path, storage_key: str) -> Path:
        """Atomically move the temp file to its final key (same filesystem)."""
        final_path = self.resolve_key(storage_key)
        temp_resolved = temp_path.resolve()  # noqa: ASYNC240  (既有 v0.8 同步路径校验，本版仅纳入版本控制)
        try:
            temp_resolved.relative_to(self.temp_dir().resolve())
        except ValueError as exc:
            raise StorageValidationError(
                "INVALID_STORAGE_KEY", "非法的存储键"
            ) from exc

        def _move() -> None:
            final_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temp_resolved, final_path)

        await anyio.to_thread.run_sync(_move)
        return final_path

    async def cleanup_temp(self, temp_path: Path) -> None:
        temp_resolved = temp_path.resolve()  # noqa: ASYNC240  (既有 v0.8 同步路径校验，本版仅纳入版本控制)
        try:
            temp_resolved.relative_to(self.temp_dir().resolve())
        except ValueError:
            return

        def _unlink() -> None:
            try:
                os.unlink(temp_resolved)
            except FileNotFoundError:
                pass

        await anyio.to_thread.run_sync(_unlink)

    async def delete(self, storage_key: str) -> None:
        """Delete the exact file for a validated relative key; missing = success."""
        final_path = self.resolve_key(storage_key)

        def _unlink() -> None:
            try:
                os.unlink(final_path)
            except FileNotFoundError:
                pass

        await anyio.to_thread.run_sync(_unlink)

    async def read_bytes(self, storage_key: str, max_bytes: int) -> bytes:
        """Read one exact validated file, bounded by max_bytes, in a thread.

        Missing files, illegal keys and IO errors raise StorageValidationError
        with safe codes; the worker maps them to PARSE-stage errors. Never
        reads directories or globs.
        """
        final_path = self.resolve_key(storage_key)

        def _read() -> bytes:
            if not os.path.isfile(final_path):
                raise StorageValidationError("STORAGE_FILE_MISSING", "源文件不存在")
            size = os.path.getsize(final_path)
            if size > max_bytes:
                raise StorageValidationError("FILE_TOO_LARGE", "文件大小超过限制")
            with open(final_path, "rb") as handle:
                return handle.read(max_bytes)

        try:
            return await anyio.to_thread.run_sync(_read)
        except StorageValidationError:
            raise
        except OSError as exc:
            raise StorageValidationError("STORAGE_IO_ERROR", "存储 IO 暂时失败") from exc

    async def exists(self, storage_key: str) -> bool:
        """True when the exact validated key currently exists on disk."""
        final_path = self.resolve_key(storage_key)

        def _check() -> bool:
            return os.path.isfile(final_path)

        return await anyio.to_thread.run_sync(_check)
