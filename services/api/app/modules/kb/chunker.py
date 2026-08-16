import re

_BOUNDARY = re.compile(r"[。！？；\n！？；，,.!?;:]")


def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    """按句子边界切片，保持重叠。优先在标点/换行处断开；无边界时硬切。

    不变量：所有块严格满足 len(chunk) <= size；相邻块满足
    chunks[i + 1].startswith(chunks[i][-overlap:])（首尾重叠，字符可重复不丢失）。
    实现统一为「先合并上一块尾段再切割」：任何跨块拼接（软衔接或长句硬切）
    都先与 carried tail 合并，再按 size 切割，杜绝超限块与重叠断裂。
    """
    if size < 1:
        raise ValueError("size must be >= 1")
    if overlap < 0 or overlap >= size:
        raise ValueError("overlap must satisfy 0 <= overlap < size")
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    chunks: list[str] = []
    buffer = ""
    for sentence in _split_sentences(text):
        if not sentence:
            continue
        if buffer and len(buffer) + len(sentence) > size:
            chunks.append(buffer)
            buffer = buffer[-overlap:] if overlap else ""
        piece = buffer + sentence
        buffer = ""
        while len(piece) > size:
            chunks.append(piece[:size])
            piece = piece[size - overlap :] if overlap else piece[size:]
        buffer = piece
    if buffer:
        chunks.append(buffer)
    return chunks


def _split_sentences(text: str) -> list[str]:
    parts: list[str] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        end = m.end()
        if end - start >= 1:
            parts.append(text[start:end])
            start = end
    if start < len(text):
        parts.append(text[start:])
    return parts or [text]
