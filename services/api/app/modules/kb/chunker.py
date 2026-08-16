import re

_BOUNDARY = re.compile(r"[。！？；\n！？；，,.!?;:]")


def chunk_text(text: str, size: int = 500, overlap: int = 50) -> list[str]:
    """按句子边界切片，保持重叠。优先在标点/换行处断开；无边界时硬切。"""
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    sentences = _split_sentences(text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if not sentence:
            continue
        while len(sentence) > size:
            if current:
                chunks.append(current)
                current = current[-overlap:] if overlap else ""
            chunks.append(sentence[:size])
            sentence = sentence[size - overlap :] if overlap else sentence[size:]
        if len(current) + len(sentence) > size:
            chunks.append(current)
            current = (current[-overlap:] if overlap else "") + sentence
        else:
            current += sentence
    if current:
        chunks.append(current)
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
