from dataclasses import dataclass

_POSITIVE = [
    "太好了", "棒", "厉害", "感谢", "谢谢", "不错", "满意", "完美", "喜欢",
    "great", "thanks", "awesome", "nice",
]
_NEGATIVE = [
    "糟糕", "太差", "报错", "失败", "问题", "错误", "坏了", "崩溃", "垃圾",
    "不行", "慢死", "bug", "error", "broken", "fail", "slow",
]
_URGENT = [
    "立刻", "马上", "紧急", "尽快", "赶紧", "现在就要", "urgent", "asap",
    "immediately", "现在！", "立刻！",
]

# 否定前缀：紧邻负面关键词前出现时，该关键词视为被否定（如「没问题」）
_NEGATION_PREFIXES = ("没", "无", "不")
# 消解后缀：「问题解决」类表述中负面词被消解（「我的问题解决了」不是负面）
_RESOLVED_SUFFIX = "解决"


@dataclass
class SentimentResult:
    label: str  # positive | negative | neutral
    urgent: bool
    tone: str  # enthusiastic | calm | urgent | neutral


def _count_negative(text: str) -> int:
    """负面关键词计数：剔除否定对（紧邻前的 没/无/不）与被「解决」消解的关键词。"""
    count = 0
    for word in _NEGATIVE:
        start = 0
        while True:
            idx = text.find(word, start)
            if idx < 0:
                break
            prev = text[idx - 1] if idx > 0 else ""
            resolved = word == "问题" and text[idx + len(word):].startswith(_RESOLVED_SUFFIX)
            if prev not in _NEGATION_PREFIXES and not resolved:
                count += 1
            start = idx + len(word)
    return count


def analyze_sentiment(text: str) -> SentimentResult:
    lower = text.lower()
    pos = sum(1 for w in _POSITIVE if w in lower)
    neg = _count_negative(lower)
    urgent = any(w in lower or w in text for w in _URGENT)
    if urgent:
        return SentimentResult(
            label="positive" if pos > neg else "negative", urgent=True, tone="urgent"
        )
    if neg > pos:
        return SentimentResult(label="negative", urgent=False, tone="calm")
    if pos > neg:
        return SentimentResult(label="positive", urgent=False, tone="enthusiastic")
    return SentimentResult(label="neutral", urgent=False, tone="neutral")
