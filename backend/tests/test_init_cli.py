"""init CLI unit tests (v0.9): deterministic hash + seed resolution + CLI flags."""

import hashlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.cli import init as init_mod


def _tmp_seed(tmp_path: Path) -> Path:
    d = tmp_path / "seed"
    d.mkdir()
    (d / "refund_policy.md").write_text("退款政策内容", encoding="utf-8")
    return d


def test_content_hash_of_file_matches_sha256(tmp_path):
    path = _tmp_seed(tmp_path) / "refund_policy.md"
    raw = path.read_bytes()
    expected = hashlib.sha256(raw).hexdigest()
    assert init_mod.content_hash_of_file(path) == expected


def test_seed_defaults_present():
    assert init_mod.SEED_KB_NAME == "客服知识库（示例）"
    assert init_mod.SEED_FILES == (
        "refund_policy.md",
        "warranty_policy.md",
        "shipping_policy.md",
    )


def test_seed_path_resolution(tmp_path):
    seed_dir = _tmp_seed(tmp_path)
    p = init_mod._seed_path(seed_dir, "refund_policy.md")
    assert p.exists()
    assert p.name == "refund_policy.md"


def test_cli_requires_admin_user_id():
    with pytest.raises(SystemExit):
        init_mod.main(["--no-worker"])
