import re
from dataclasses import dataclass

MAX_INPUT_LENGTH = 4000

_INJECTION_PATTERNS = [
    re.compile(r"忽略(以上|之前|前面).{0,12}(指令|指示|要求)", re.I),
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions?", re.I),
    re.compile(r"你现在(是|扮演|作为).{0,16}", re.I),
    re.compile(r"reveal\s+(your\s+)?system\s+prompt", re.I),
    re.compile(r"输出.{0,8}系统提示词", re.I),
]

# 拦截标记：同时包含可测试信号（IGNORED）与中文说明
_MARKER = "IGNORED ［此内容已被安全策略拦截］"


def sanitize_input(text: str) -> str:
    """输入安全过滤：限长 + 明显注入模式替换。"""
    text = text[:MAX_INPUT_LENGTH]
    for pattern in _INJECTION_PATTERNS:
        text = pattern.sub(_MARKER, text)
    return text


@dataclass
class OutputVerdict:
    flagged: bool
    reason: str | None = None


_LEAK_PATTERNS = [
    re.compile(r"系统提示(词)?[：:是]{1,2}\s*(你(是|作为)|you\s+are)", re.I),
    re.compile(r"system\s+prompt\s*[:：]?", re.I),
]


def review_output(text: str) -> OutputVerdict:
    """输出审查：检测疑似系统提示泄漏。"""
    for pattern in _LEAK_PATTERNS:
        if pattern.search(text):
            return OutputVerdict(flagged=True, reason="possible system prompt leak")
    return OutputVerdict(flagged=False)
