import json

import httpx
import pytest
import respx
from httpx import Response

from app.modules.chat.providers import OpenAICompatProvider


def _chunk(delta: dict) -> bytes:
    return b"data: " + json.dumps(delta).encode() + b"\n\n"


@respx.mock
async def test_provider_streams_text_and_usage():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"role": "assistant"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {"content": "你好"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {"content": "，贾维斯"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 6},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = []
    async for ev in provider.chat_stream([{"role": "user", "content": "hi"}], tools=[]):
        events.append(ev)
    assert [e.delta for e in events if e.delta] == ["你好", "，贾维斯"]
    assert events[-1].kind == "done"
    assert events[-1].usage == {"prompt_tokens": 10, "completion_tokens": 6}


@respx.mock
async def test_provider_streams_tool_call():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [{
                            "index": 0,
                            "id": "call_1",
                            "function": {"name": "get_time", "arguments": ""},
                        }]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{}"}}]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = []
    async for ev in provider.chat_stream(
        [{"role": "user", "content": "现在几点"}],
        tools=[{"type": "function", "function": {"name": "get_time"}}],
    ):
        events.append(ev)
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.name == "get_time"
    assert tool_events[0].tool_call.arguments == {}


@respx.mock
async def test_provider_chat_aggregates_deltas():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "现在是"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {"content": "下午三点"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "stop"}],
                    "usage": None,
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    assert await provider.chat([{"role": "user", "content": "几点"}]) == "现在是下午三点"


@respx.mock
async def test_provider_usage_only_final_chunk():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "结果"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 1}}),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.kind for e in events] == ["delta", "done"]
    assert events[-1].usage == {"prompt_tokens": 3, "completion_tokens": 1}


@respx.mock
async def test_provider_two_parallel_tool_calls():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {
                                "index": 0,
                                "id": "call_0",
                                "function": {"name": "get_time", "arguments": '{"tz":'},
                            },
                            {
                                "index": 1,
                                "id": "call_1",
                                "function": {"name": "get_weather", "arguments": '{"city":"'},
                            },
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {"index": 0, "function": {"arguments": '"Asia/Shanghai"}'}},
                            {"index": 1, "function": {"arguments": '\\u6df1\\u5733"}'}},
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 3},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "几点"}])]
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert [t.tool_call.name for t in tool_events] == ["get_time", "get_weather"]
    assert tool_events[0].tool_call.arguments == {"tz": "Asia/Shanghai"}
    assert tool_events[1].tool_call.arguments == {"city": "深圳"}
    assert [e.kind for e in events] == ["tool_call", "tool_call", "done"]


@respx.mock
async def test_provider_http_error_propagates():
    respx.post("https://llm.test/v1/chat/completions").mock(return_value=Response(500, text="boom"))
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    with pytest.raises(httpx.HTTPStatusError):
        async for _ in provider.chat_stream([{"role": "user", "content": "hi"}]):
            pass


@respx.mock
async def test_provider_finish_reason_length_yields_done():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "截断的文本"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "length"}],
                    "usage": {"prompt_tokens": 8, "completion_tokens": 200},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.kind for e in events] == ["delta", "done"]
    assert events[-1].usage == {"prompt_tokens": 8, "completion_tokens": 200}


@respx.mock
async def test_provider_done_without_stop_chunk():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "hello"}, "finish_reason": None}],
                    "usage": None,
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.kind for e in events] == ["delta", "done"]


@respx.mock
async def test_provider_parses_escaped_unicode_arguments():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {
                                    "name": "get_weather",
                                    "arguments": '{"city":"\\u6df1\\u5733"}',
                                },
                            },
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                    "usage": None,
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "天气"}])]
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.arguments == {"city": "深圳"}


@respx.mock
async def test_provider_malformed_arguments_parsed_as_empty():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "get_time", "arguments": '{"city":'},
                            },
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                    "usage": None,
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert len(tool_events) == 1
    assert tool_events[0].tool_call.arguments == {}
    assert events[-1].kind == "done"


@respx.mock
async def test_provider_retries_without_stream_options_on_400():
    def handler(request: httpx.Request) -> Response:
        if request.content and b"stream_options" in request.content:
            return Response(400, text="unknown field: stream_options")
        return Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "ok"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                }),
                b"data: [DONE]\n\n",
            ]),
        )

    route = respx.post("https://llm.test/v1/chat/completions").mock(side_effect=handler)
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert route.call_count == 2
    assert [e.delta for e in events if e.delta] == ["ok"]
    assert events[-1].kind == "done"
    assert b"stream_options" not in route.calls[1].request.content


@respx.mock
async def test_provider_flushes_tool_buf_on_done_without_finish_reason():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "get_time", "arguments": ""},
                            },
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {"index": 0, "function": {"arguments": '{"tz":"Asia/Shanghai"}'}},
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.kind for e in events] == ["tool_call", "done"]
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert tool_events[0].tool_call.name == "get_time"
    assert tool_events[0].tool_call.arguments == {"tz": "Asia/Shanghai"}


@respx.mock
async def test_provider_skips_malformed_json_chunk():
    """非法 JSON 的 data: 行被跳过，流继续（不 500、不吞后续事件）。"""
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{"delta": {"content": "a"}, "finish_reason": None}],
                    "usage": None,
                }),
                b"data: {not-json\n\n",
                _chunk({
                    "choices": [{"delta": {"content": "b"}, "finish_reason": None}],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.delta for e in events if e.delta] == ["a", "b"]
    assert events[-1].kind == "done"
    assert events[-1].usage == {"prompt_tokens": 1, "completion_tokens": 1}


def test_get_llm_provider_raises_when_not_configured(monkeypatch):
    """LLM 未配置（JARVIS_LLM_BASE_URL/API_KEY 为空）→ 构造 provider 必须失败（fail closed）。"""
    from app.core.config import Settings
    from app.modules.chat import providers

    monkeypatch.setattr(providers, "get_settings", lambda: Settings())
    with pytest.raises(RuntimeError, match="JARVIS_LLM_BASE_URL"):
        providers.get_llm_provider()


def test_get_llm_provider_returns_openai_compat_when_configured(monkeypatch):
    from app.core.config import Settings
    from app.modules.chat import providers

    monkeypatch.setattr(
        providers, "get_settings",
        lambda: Settings(llm_base_url="https://llm.test/v1", llm_api_key="k"),
    )
    provider = providers.get_llm_provider()
    assert isinstance(provider, OpenAICompatProvider)
    assert provider.base_url == "https://llm.test/v1"
    assert provider.api_key == "k"


@respx.mock
async def test_provider_flushes_tool_buf_on_stop_finish_reason():
    respx.post("https://llm.test/v1/chat/completions").mock(
        return_value=Response(
            200,
            content=b"".join([
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {
                                "index": 0,
                                "id": "call_1",
                                "function": {"name": "get_time", "arguments": ""},
                            },
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{
                        "delta": {"tool_calls": [
                            {"index": 0, "function": {"arguments": '{"tz":"Asia/Shanghai"}'}},
                        ]},
                        "finish_reason": None,
                    }],
                    "usage": None,
                }),
                _chunk({
                    "choices": [{"delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                }),
                b"data: [DONE]\n\n",
            ]),
        ),
    )
    provider = OpenAICompatProvider(base_url="https://llm.test/v1", api_key="k", model="m")
    events = [ev async for ev in provider.chat_stream([{"role": "user", "content": "hi"}])]
    assert [e.kind for e in events] == ["tool_call", "done"]
    tool_events = [e for e in events if e.kind == "tool_call"]
    assert tool_events[0].tool_call.arguments == {"tz": "Asia/Shanghai"}
    assert events[-1].usage == {"prompt_tokens": 2, "completion_tokens": 1}
