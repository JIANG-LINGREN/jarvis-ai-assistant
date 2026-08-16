"""M5-4 指标埋点 smoke 测试：inc/observe 后默认 registry 中可见对应序列。"""

from prometheus_client import generate_latest

from app.core.metrics import (
    LLM_CALLS,
    LLM_LATENCY,
    RAG_RETRIEVALS,
    TOKEN_USAGE,
    _normalize_path,
)


def test_metrics_inc_visible_in_registry():
    # 使用独立 label 值，避免与真实调用（openai_compat 等）的计数互相干扰
    LLM_CALLS.labels("smoke").inc()
    LLM_LATENCY.labels("smoke").observe(0.123)
    RAG_RETRIEVALS.labels("smoke").inc()
    TOKEN_USAGE.labels("smoke_prompt").inc(3)
    text = generate_latest().decode()
    assert 'jarvis_llm_calls_total{provider="smoke"} 1.0' in text
    assert 'jarvis_llm_call_duration_seconds_count{provider="smoke"} 1.0' in text
    assert 'jarvis_rag_retrievals_total{mode="smoke"} 1.0' in text
    assert 'jarvis_llm_tokens_total{kind="smoke_prompt"} 3.0' in text


def test_normalize_path_dynamic_segments():
    """动态段（UUID/数字）归一化为 {id}。"""
    assert _normalize_path(
        "/api/v1/chat/sessions/550e8400-e29b-41d4-a716-446655440000/messages"
    ) == "/api/v1/chat/sessions/{id}/messages"
    assert _normalize_path("/admin/users/42") == "/admin/users/{id}"
    assert (
        _normalize_path("/api/v1/kb/documents/550e8400-e29b-41d4-a716-446655440000")
        == "/api/v1/kb/documents/{id}"
    )


def test_normalize_path_tools_slug():
    """工具名是任意字符串（非 UUID 非数字），必须特例为 {name}。"""
    assert _normalize_path("/api/v1/tools/unique-name-xyz-42/run") == "/api/v1/tools/{name}/run"
    assert _normalize_path("/api/v1/tools/get_time/run") == "/api/v1/tools/{name}/run"
    assert (
        _normalize_path("/tools/550e8400-e29b-41d4-a716-446655440000/run")
        == "/tools/{name}/run"
    )


def test_normalize_path_static_unchanged():
    """静态路径原样保留。"""
    assert _normalize_path("/healthz") == "/healthz"
    assert _normalize_path("/metrics") == "/metrics"
    assert _normalize_path("/api/v1/auth/login") == "/api/v1/auth/login"
    assert _normalize_path("/api/v1/kb/search") == "/api/v1/kb/search"
