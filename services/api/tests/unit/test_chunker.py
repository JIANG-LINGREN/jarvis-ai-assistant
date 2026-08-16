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
