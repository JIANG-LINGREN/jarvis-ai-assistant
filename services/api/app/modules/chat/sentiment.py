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


@dataclass
class SentimentResult:
    label: str  # positive | negative | neutral
    urgent: bool
    tone: str  # enthusiastic | calm | urgent | neutral


def analyze_sentiment(text: str) -> SentimentResult:
    lower = text.lower()
    pos = sum(1 for w in _POSITIVE if w in lower)
    neg = sum(1 for w in _NEGATIVE if w in lower)
    urgent = any(w in lower or w in text for w in _URGENT)
    if urgent:
        return SentimentResult(
            label="negative" if neg >= pos else "neutral", urgent=True, tone="urgent"
        )
    if neg > pos:
        return SentimentResult(label="negative", urgent=False, tone="calm")
    if pos > neg:
        return SentimentResult(label="positive", urgent=False, tone="enthusiastic")
    return SentimentResult(label="neutral", urgent=False, tone="neutral")
