"""LocalDocumentStorage tests with real temp directories (no DB)."""

import hashlib
from pathlib import Path

import pytest

from app.storage.local_document_storage import (
    EmptyFileError,
    FileTooLargeError,
    LocalDocumentStorage,
    ReceivedUpload,
    StorageValidationError,
    UnsupportedContentError,
    sanitize_display_name,
    storage_key_for,
)


def _root(tmp_path: Path) -> Path:
    return tmp_path / "storage" / "documents"


def _chunks(data: bytes, size: int = 70000):
    async def gen():
        for i in range(0, len(data), size):
            yield data[i : i + size]

    return gen()


async def _receive(storage, data: bytes, max_bytes: int) -> ReceivedUpload:
    return await storage.receive(_chunks(data), max_bytes)


class TestRootValidation:
    def test_rejects_home_and_fs_root(self, tmp_path, monkeypatch):
        import app.storage.local_document_storage as module

        monkeypatch.setattr(module, "PROJECT_ROOT", tmp_path)
        with pytest.raises(ValueError):
            LocalDocumentStorage(Path.home())
        with pytest.raises(ValueError):
            LocalDocumentStorage(Path(tmp_path.anchor))
        with pytest.raises(ValueError):
            LocalDocumentStorage(tmp_path)  # 项目根


class TestStreamingAndSniffing:
    async def test_accepts_text_and_hashes(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        data = ("这是中文内容\n" * 100).encode("utf-8")
        received = await _receive(storage, data, 10 * 1024 * 1024)
        assert received.file_size == len(data)
        assert received.content_hash == hashlib.sha256(data).hexdigest()
        assert received.temp_path.exists()

    async def test_exact_limit_allowed_plus_one_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        max_bytes = 1024
        await _receive(storage, b"a" * max_bytes, max_bytes)
        with pytest.raises(FileTooLargeError):
            await _receive(storage, b"a" * (max_bytes + 1), max_bytes)

    @pytest.mark.parametrize(
        "signature",
        [
            b"%PDF-1.4\n",
            b"PK\x03\x04binary",
            b"\x89PNG\r\n\x1a\n",
            b"\xff\xd8\xff\xe0",
            b"GIF89a",
            b"MZ\x90\x00",
            b"\x7fELF",
        ],
    )
    async def test_binary_signatures_rejected(self, tmp_path, signature):
        storage = LocalDocumentStorage(_root(tmp_path))
        with pytest.raises(UnsupportedContentError):
            await _receive(storage, signature + b"payload", 1024 * 1024)

    async def test_nul_anywhere_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        with pytest.raises(UnsupportedContentError):
            await _receive(storage, b"ok" + b"\x00" + b"after", 1024 * 1024)

    async def test_high_control_ratio_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        # 10% 控制字节（排除 TAB/LF/CR）→ 拒绝
        payload = b"x" * 90 + b"\x01" * 10
        with pytest.raises(UnsupportedContentError):
            await _receive(storage, payload, 1024 * 1024)

    async def test_low_control_ratio_allowed(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        payload = b"line\n" * 50  # LF 不算控制字节
        received = await _receive(storage, payload, 1024 * 1024)
        assert received.file_size == len(payload)

    async def test_empty_file_rejected_and_temp_cleaned(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        with pytest.raises(EmptyFileError):
            await _receive(storage, b"", 1024 * 1024)
        assert list((_root(tmp_path) / ".tmp").glob("*.tmp")) == []

    async def test_cancelled_receive_cleans_temp(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))

        async def chunks():
            yield b"first"
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            await storage.receive(chunks(), 1024 * 1024)
        assert list((_root(tmp_path) / ".tmp").glob("*.tmp")) == []


class TestCommitAndDelete:
    async def test_atomic_commit_and_exact_delete(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        received = await _receive(storage, b"hello world", 1024 * 1024)
        key = storage_key_for("kb1", "doc1", ".txt")
        final = await storage.commit(received.temp_path, key)
        assert final == (_root(tmp_path) / key).resolve()
        assert final.read_bytes() == b"hello world"
        assert not received.temp_path.exists()
        await storage.delete(key)
        assert not final.exists()
        await storage.delete(key)  # 幂等

    async def test_invalid_key_rejected(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        for bad in ("../escape.txt", "/abs.txt", "a/../../b.txt"):
            with pytest.raises(StorageValidationError):
                storage.resolve_key(bad)
        with pytest.raises(StorageValidationError):
            storage.resolve_key("x" * 600)

    async def test_commit_rejects_non_temp_source(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        outside = tmp_path / "outside.tmp"
        outside.write_bytes(b"x")
        with pytest.raises(StorageValidationError):
            await storage.commit(outside, "kb1/doc1/doc1.txt")

    async def test_commit_never_escapes_root(self, tmp_path):
        storage = LocalDocumentStorage(_root(tmp_path))
        received = await _receive(storage, b"data", 1024 * 1024)
        with pytest.raises(StorageValidationError):
            await storage.commit(received.temp_path, "../escape.txt")


class TestDisplayName:
    def test_windows_and_unix_traversal(self):
        assert sanitize_display_name(r"C:\\evil\\..\\name.txt", ".txt") == "name.txt"
        assert sanitize_display_name("a/b/c.md", ".md") == "c.md"
        assert sanitize_display_name("..\\..\\x.txt", ".txt") == "x.txt"

    def test_control_chars_stripped_and_empty_fallback(self):
        name = sanitize_display_name("bad\x00\x01name.txt", ".txt")
        assert "\x00" not in name and "\x01" not in name
        assert sanitize_display_name("", ".txt") == "document.txt"
        assert sanitize_display_name("   ", ".md") == "document.md"

    def test_capped_at_255_keeping_extension(self):
        name = sanitize_display_name("字" * 300 + ".txt", ".txt")
        assert len(name) == 255
        assert name.endswith(".txt")

    def test_case_preserved(self):
        assert sanitize_display_name("Name.TXT", ".txt") == "Name.txt"
