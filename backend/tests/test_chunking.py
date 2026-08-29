"""Chunker tests: invariants, determinism, stable IDs, structure preservation."""

from app.ai.chunking.structure_aware import chunk_document
from app.ai.indexing.config import (
    build_index_config,
    chunk_content_hash,
    chunk_point_id,
    config_hash_of,
)
from app.ai.indexing.pipeline import build_chunks
from app.ai.parsing import normalize_text, parse_markdown, parse_txt
from app.core.config import Settings

DOC_ID = "22222222-2222-2222-2222-222222222222"
CONFIG_HASH = config_hash_of(build_index_config(Settings(_env_file=None)))


def _chunk_txt(text: str, **kw):
    parsed = parse_txt(normalize_text(text))
    return chunk_document(parsed, target=500, maximum=700, minimum=80, overlap=100, **kw)


def _chunk_md(text: str, **kw):
    parsed = parse_markdown(normalize_text(text))
    return chunk_document(parsed, target=500, maximum=700, minimum=80, overlap=100, **kw)


class TestChunkInvariants:
    def test_short_document_single_chunk(self):
        specs = _chunk_txt("一段简短的说明文字。")
        assert len(specs) == 1
        assert specs[0].content == "一段简短的说明文字。"
        assert specs[0].index == 0

    def test_long_document_chunks_ordered_within_max(self):
        body = "这是第{i}句，包含足够长的中文内容用于切块测试。"
        text = "".join(body.format(i=i) for i in range(60))
        specs = _chunk_txt(text)
        assert len(specs) > 1
        for spec in specs:
            assert 0 < len(spec.content) <= 700
        indexes = [s.index for s in specs]
        assert indexes == list(range(len(specs)))

    def test_overlap_preserved_between_long_chunks(self):
        body = "长句内容" * 200  # 1600 字符
        specs = _chunk_txt(body)
        assert len(specs) >= 2
        # 下一块应包含上一块尾部约 overlap 字符（相邻长块保留约 100 字符 overlap）
        assert specs[1].content[:100] == specs[0].content[-100:] or any(
            specs[1].content.startswith(specs[0].content[-overlap:])
            for overlap in range(60, 101)
        )

    def test_short_fragment_merged_into_previous(self):
        # 短于 80 的段落应与相邻文本块合并
        text = "这是一段足够长的段落，用来占据前一个块的空间。"
        text += "短。"  # 极短片段
        specs = _chunk_txt(text)
        assert len(specs) == 1
        assert "短。" in specs[0].content

    def test_heading_path_in_content_and_heading_field(self):
        md = "# 售后政策\n\n## 退货条件\n\n" + "很长的正文内容。" * 50
        specs = _chunk_md(md)
        assert specs[0].heading == "售后政策 > 退货条件"
        assert specs[0].content.startswith("售后政策 > 退货条件")

    def test_table_header_kept_in_every_chunk(self):
        md = "# 价格表\n\n| 型号 | 价格 |\n| --- | --- |\n" + "\n".join(
            f"| 型号{i} | {i} 元 |" for i in range(80)
        )
        specs = _chunk_md(md)
        assert len(specs) > 1
        for spec in specs:
            # 每个切块都保留表头语义（heading 前缀之后）
            assert "| 型号 | 价格 |" in spec.content

    def test_code_block_not_merged_with_text(self):
        text = "短文本。\n\n```\n" + "code line\n" * 30 + "```"
        specs = _chunk_md(text)
        assert len(specs) >= 2


class TestDeterminism:
    def test_same_input_same_chunks(self):
        text = "确定性测试文本。" * 40
        first = _chunk_txt(text)
        second = _chunk_txt(text)
        assert [s.content for s in first] == [s.content for s in second]

    def test_pipeline_stable_ids(self):
        raw = ("稳定 ID 测试。\n\n" + "第二段内容。" * 30).encode("utf-8")
        chunks_a = build_chunks(
            document_id=DOC_ID,
            raw_bytes=raw,
            source_type="txt",
            config_hash=CONFIG_HASH,
            chunk_target=500,
            chunk_max=700,
            chunk_min=80,
            chunk_overlap=100,
        )
        chunks_b = build_chunks(
            document_id=DOC_ID,
            raw_bytes=raw,
            source_type="txt",
            config_hash=CONFIG_HASH,
            chunk_target=500,
            chunk_max=700,
            chunk_min=80,
            chunk_overlap=100,
        )
        assert [(c.id, c.content_hash, c.chunk_index) for c in chunks_a] == [
            (c.id, c.content_hash, c.chunk_index) for c in chunks_b
        ]

    def test_content_change_changes_hash_and_id(self):
        raw_a = "原内容。" * 30
        raw_b = "修改后的内容。" * 30
        chunks_a = build_chunks(
            document_id=DOC_ID, raw_bytes=raw_a.encode("utf-8"), source_type="txt",
            config_hash=CONFIG_HASH, chunk_target=500, chunk_max=700,
            chunk_min=80, chunk_overlap=100,
        )
        chunks_b = build_chunks(
            document_id=DOC_ID, raw_bytes=raw_b.encode("utf-8"), source_type="txt",
            config_hash=CONFIG_HASH, chunk_target=500, chunk_max=700,
            chunk_min=80, chunk_overlap=100,
        )
        assert [c.id for c in chunks_a] != [c.id for c in chunks_b]

    def test_config_change_changes_id_but_not_content(self):
        raw = "配置哈希测试。" * 30
        other_hash = "f" * 64
        chunks_a = build_chunks(
            document_id=DOC_ID, raw_bytes=raw.encode("utf-8"), source_type="txt",
            config_hash=CONFIG_HASH, chunk_target=500, chunk_max=700,
            chunk_min=80, chunk_overlap=100,
        )
        chunks_b = build_chunks(
            document_id=DOC_ID, raw_bytes=raw.encode("utf-8"), source_type="txt",
            config_hash=other_hash, chunk_target=500, chunk_max=700,
            chunk_min=80, chunk_overlap=100,
        )
        assert [c.content for c in chunks_a] == [c.content for c in chunks_b]
        assert [c.id for c in chunks_a] != [c.id for c in chunks_b]


class TestPointIds:
    def test_uuid5_formula(self):
        content = "示例内容"
        content_hash = chunk_content_hash(content)
        point_id = chunk_point_id(DOC_ID, CONFIG_HASH, 0, content_hash)
        import uuid

        assert uuid.UUID(point_id).version == 5
        # 相同输入必然相同输出
        assert point_id == chunk_point_id(DOC_ID, CONFIG_HASH, 0, content_hash)

    def test_char_count_and_metadata(self):
        raw = "元数据测试。".encode()
        chunks = build_chunks(
            document_id=DOC_ID, raw_bytes=raw, source_type="txt",
            config_hash=CONFIG_HASH, chunk_target=500, chunk_max=700,
            chunk_min=80, chunk_overlap=100,
        )
        assert chunks[0].char_count == len("元数据测试。")
        assert chunks[0].metadata_json["source_type"] == "txt"
        assert chunks[0].metadata_json["parser_version"] == "text-structure-v1"
        assert chunks[0].metadata_json["chunk_strategy"] == "structure-recursive"
        assert "path" not in chunks[0].metadata_json
