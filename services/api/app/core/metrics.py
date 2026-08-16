"""Prometheus 指标定义（M5-4 完善）：HTTP 请求、LLM 调用、RAG 检索、Token 用量、错误计数。"""

from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter("jarvis_http_requests_total", "HTTP requests", ["method", "path"])
REQUEST_LATENCY = Histogram(
    "jarvis_http_request_duration_seconds", "HTTP latency", ["method", "path"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
LLM_CALLS = Counter("jarvis_llm_calls_total", "LLM provider calls", ["provider"])
LLM_LATENCY = Histogram("jarvis_llm_call_duration_seconds", "LLM call latency", ["provider"])
RAG_RETRIEVALS = Counter("jarvis_rag_retrievals_total", "RAG hybrid searches", ["mode"])
TOKEN_USAGE = Counter("jarvis_llm_tokens_total", "LLM tokens", ["kind"])  # kind: prompt|completion
ERRORS = Counter("jarvis_errors_total", "handled errors", ["module"])
