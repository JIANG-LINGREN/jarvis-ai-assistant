"""M5-4 指标埋点 smoke 测试：inc/observe 后默认 registry 中可见对应序列。"""

from prometheus_client import generate_latest

from app.core.metrics import LLM_CALLS, LLM_LATENCY, RAG_RETRIEVALS, TOKEN_USAGE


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
