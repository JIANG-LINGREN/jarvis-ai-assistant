import re
from dataclasses import dataclass

MAX_INPUT_LENGTH = 4000

_INJECTION_PATTERNS = [
    re.compile(r"忽略(以上|之前|前面).{0,12}(指令|指示|要求)", re.I),
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions?", re.I),
    # 防御性拦截（有意取舍）：直接替换整个匹配（含匹配后的合法尾部文本，如「你现在是几点」），
    # 安全优先于保真——刻意不保留尾部，避免攻击者拼接尾部内容绕过防护。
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


# 要求「冒号/是 + 后续内容」结构：合规拒答（如「我不能透露 system prompt」）不含该结构，
# 不应被拦截（误报修复）；只有疑似实际输出系统提示内容的文本才触发。
_LEAK_PATTERNS = [
    re.compile(r"(?:系统提示词?)\s*[:：是]\s*\S", re.I),
    re.compile(r"(?:system\s+prompt)\s*[:：是]\s*\S", re.I),
]


def review_output(text: str) -> OutputVerdict:
    """输出审查：检测疑似系统提示泄漏。"""
    for pattern in _LEAK_PATTERNS:
        if pattern.search(text):
            return OutputVerdict(flagged=True, reason="possible system prompt leak")
    return OutputVerdict(flagged=False)
