"""Prometheus 指标定义（M5-4 完善）：HTTP 请求、LLM 调用、RAG 检索、Token 用量、错误计数。"""

import re

from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter("jarvis_http_requests_total", "HTTP requests", ["method", "path"])
REQUEST_LATENCY = Histogram(
    "jarvis_http_request_duration_seconds", "HTTP latency", ["method", "path"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
LLM_CALLS = Counter("jarvis_llm_calls_total", "LLM provider calls", ["provider"])
LLM_LATENCY = Histogram(
    "jarvis_llm_call_duration_seconds", "LLM call latency", ["provider"],
    buckets=(0.5, 1, 2.5, 5, 10, 20, 40, 60),  # 上限对齐 httpx 60s 超时，避免长推理全落 +Inf
)
RAG_RETRIEVALS = Counter("jarvis_rag_retrievals_total", "RAG hybrid searches", ["mode"])
# kind: prompt|completion
TOKEN_USAGE = Counter("jarvis_llm_tokens_total", "LLM tokens", ["kind"])
ERRORS = Counter("jarvis_errors_total", "handled errors", ["module"])

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_TOOLS_RUN_RE = re.compile(r"^(.*)/tools/[^/]+/run$")


def _normalize_path(path: str) -> str:
    """归一化 HTTP path label，避免动态段造成高基数。

    - UUID 段（36 字符带横线）与纯数字段 → {id}
    - /tools/<slug>/run 的工具名是任意字符串，单独特例为 {name}
    - 静态路径（/healthz、/api/v1/auth/*、/api/v1/kb/search 等）原样保留
    """
    m = _TOOLS_RUN_RE.match(path)
    if m:
        return f"{m.group(1)}/tools/{{name}}/run"
    parts = path.split("/")
    normalized = []
    for part in parts:
        if _UUID_RE.fullmatch(part) or part.isdigit():
            normalized.append("{id}")
        else:
            normalized.append(part)
    return "/".join(normalized)
