import json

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
