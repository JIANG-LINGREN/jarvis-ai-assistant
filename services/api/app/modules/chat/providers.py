import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from app.core.config import get_settings


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMStreamEvent:
    kind: Literal["delta", "tool_call", "done"]
    delta: str | None = None
    tool_call: ToolCall | None = None
    usage: dict[str, int] | None = None


class LLMProvider(Protocol):
    async def chat_stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AsyncIterator[LLMStreamEvent]: ...

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> str: ...


class OpenAICompatProvider:
    """OpenAI 兼容协议（DeepSeek/OpenAI/通义/Ollama）。"""

    def __init__(
        self, base_url: str | None = None, api_key: str | None = None, model: str | None = None
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.llm_base_url).rstrip("/")
        self.api_key = api_key or settings.llm_api_key
        self.model = model or settings.llm_model

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    async def chat_stream(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> AsyncIterator[LLMStreamEvent]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools:
            body["tools"] = tools
        async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=10.0)) as client:
            async with client.stream(
                "POST", f"{self.base_url}/chat/completions", json=body, headers=self._headers()
            ) as resp:
                resp.raise_for_status()
                tool_buf: dict[int, dict[str, Any]] = {}
                usage: dict[str, int] | None = None
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if chunk.get("usage"):
                        usage = chunk["usage"]
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {}) or {}
                    content = delta.get("content")
                    if content:
                        yield LLMStreamEvent(kind="delta", delta=content)
                    for tc in delta.get("tool_calls") or []:
                        idx = tc.get("index", 0)
                        entry = tool_buf.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                        if tc.get("id"):
                            entry["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            entry["name"] = fn["name"]
                        if fn.get("arguments"):
                            entry["arguments"] += fn["arguments"]
                    if choices[0].get("finish_reason") == "tool_calls":
                        for idx in sorted(tool_buf):
                            entry = tool_buf[idx]
                            yield LLMStreamEvent(
                                kind="tool_call",
                                tool_call=ToolCall(
                                    id=entry["id"], name=entry["name"],
                                    arguments=json.loads(entry["arguments"] or "{}"),
                                ),
                            )
                        tool_buf.clear()
                    if choices[0].get("finish_reason") == "stop":
                        yield LLMStreamEvent(kind="done", usage=usage)

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> str:
        parts: list[str] = []
        async for ev in self.chat_stream(messages, tools):
            if ev.delta:
                parts.append(ev.delta)
        return "".join(parts)


def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    if not settings.llm_configured:
        raise RuntimeError("JARVIS_LLM_BASE_URL / JARVIS_LLM_API_KEY 未配置")
    return OpenAICompatProvider()
