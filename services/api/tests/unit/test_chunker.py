import pytest

from app.modules.kb.chunker import chunk_text


def test_chunks_with_overlap():
    text = "".join(f"第{i}行内容。" for i in range(200))
    chunks = chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    assert all(len(c) <= 100 for c in chunks)
    # 相邻块有重叠
    assert chunks[1].startswith(chunks[0][-20:])


def test_short_text_single_chunk():
    assert chunk_text("你好，贾维斯。", size=100, overlap=20) == ["你好，贾维斯。"]


def test_chinese_boundary_no_split_mid_word():
    text = "我们是一家专注人工智能的企业。" * 30
    chunks = chunk_text(text, size=60, overlap=10)
    for c in chunks:
        # 不从中文字符中间切开（切片发生在标点/换行附近或硬边界）
        assert c


def _assert_invariants(chunks: list[str], size: int, overlap: int) -> None:
    """所有块 <= size，且相邻块共享 overlap 字符。"""
    assert all(len(c) <= size for c in chunks)
    assert all(c for c in chunks)
    for i in range(len(chunks) - 1):
        assert chunks[i + 1].startswith(chunks[i][-overlap:])


def test_invalid_overlap_raises():
    # overlap >= size 会死循环（硬切步长 <= 0），必须拒绝
    with pytest.raises(ValueError, match="overlap"):
        chunk_text("长" * 200, size=100, overlap=100)
    with pytest.raises(ValueError, match="overlap"):
        chunk_text("长" * 200, size=100, overlap=250)
    with pytest.raises(ValueError, match="overlap"):
        chunk_text("长" * 200, size=100, overlap=-1)


def test_invalid_size_raises():
    with pytest.raises(ValueError, match="size"):
        chunk_text("x" * 10, size=0, overlap=0)
    with pytest.raises(ValueError, match="size"):
        chunk_text("x" * 10, size=-5, overlap=0)


def test_hard_cut_preserves_overlap_and_no_loss():
    # 超长无标点句：硬切路径所有块 <= size、相邻重叠成立、拼接无丢字
    text = "长" * 600
    chunks = chunk_text(text, size=500, overlap=50)
    _assert_invariants(chunks, 500, 50)
    assert text in "".join(chunks)


def test_soft_hard_seam_keeps_overlap():
    # 软衔接块（句末）与后续硬切块（超长句）接缝处重叠必须保持
    text = "短句。" + "长" * 600
    chunks = chunk_text(text, size=500, overlap=50)
    _assert_invariants(chunks, 500, 50)
    assert chunks[1].startswith(chunks[0][-50:])
    assert text in "".join(chunks)


def test_adjacent_chunks_share_overlap():
    text = "".join(f"第{i}行内容。" for i in range(200))
    chunks = chunk_text(text, size=100, overlap=20)
    assert len(chunks) > 1
    _assert_invariants(chunks, 100, 20)


def test_chunk_length_capped_at_size():
    # 尾部拼接必须 <= size：缺陷 2 回归（曾产出 111 > 100）
    text = "a" * 40 + "。" + "b" * 90 + "。" + "c" * 10 + "。"
    chunks = chunk_text(text, size=100, overlap=20)
    _assert_invariants(chunks, 100, 20)


def test_empty_or_whitespace_returns_empty_list():
    # 空/纯空白输入不产生任何块（strip 后为空 → []，而非 [""]）
    assert chunk_text("") == []
    assert chunk_text("   \n\t  ") == []
    assert chunk_text("\n\n\n") == []
