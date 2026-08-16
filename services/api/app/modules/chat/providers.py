import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.metrics import LLM_CALLS, LLM_LATENCY, TOKEN_USAGE

log = get_logger(__name__)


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


def _parse_arguments(raw: str) -> dict[str, Any]:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        log.warning("malformed tool arguments dropped", raw=raw[:200])
        return {}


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
        return {
            "Authorization": f"Bearer {self.api_key or ''}",
            "Content-Type": "application/json",
        }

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
            while True:
                # 埋点：每次请求尝试前计数并记录开始时间（含 400 重试的每次尝试）
                LLM_CALLS.labels("openai_compat").inc()
                start = time.perf_counter()
                # Ollama 等厂商会 400 拒绝未知字段 stream_options：重试一次去掉它。
                # continue/raise 都会经 async with 退出并关闭该次流式响应。
                async with client.stream(
                    "POST", f"{self.base_url}/chat/completions", json=body, headers=self._headers()
                ) as resp:
                    try:
                        resp.raise_for_status()
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code == 400 and "stream_options" in body:
                            log.warning(
                                "LLM vendor rejected stream_options; retrying once without it",
                                status_code=400,
                            )
                            body.pop("stream_options")
                            continue
                        raise
                    tool_buf: dict[int, dict[str, Any]] = {}
                    usage: dict[str, int] | None = None
                    done_sent = False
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
                            entry = tool_buf.setdefault(
                                idx, {"id": "", "name": "", "arguments": ""}
                            )
                            if tc.get("id"):
                                entry["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                entry["name"] = fn["name"]
                            if fn.get("arguments"):
                                entry["arguments"] += fn["arguments"]
                        finish_reason = choices[0].get("finish_reason")
                        if finish_reason and not done_sent:
                            # 任意 finish_reason（stop/tool_calls/length/...）都结束流；
                            # 先冲刷 tool_buf（Ollama 在 stop 里带未 flush tool_calls），再发 done。
                            if finish_reason == "tool_calls" or tool_buf:
                                for idx in sorted(tool_buf):
                                    entry = tool_buf[idx]
                                    yield LLMStreamEvent(
                                        kind="tool_call",
                                        tool_call=ToolCall(
                                            id=entry["id"],
                                            name=entry["name"],
                                            arguments=_parse_arguments(entry["arguments"]),
                                        ),
                                    )
                                tool_buf.clear()
                            yield LLMStreamEvent(kind="done", usage=usage)
                            done_sent = True
                    if not done_sent:
                        # 流结束（[DONE] 或 EOF）前未出现 finish_reason：补发 done，
                        # 避免吞掉 usage 与未冲刷的工具调用。
                        if tool_buf:
                            for idx in sorted(tool_buf):
                                entry = tool_buf[idx]
                                yield LLMStreamEvent(
                                    kind="tool_call",
                                    tool_call=ToolCall(
                                        id=entry["id"],
                                        name=entry["name"],
                                        arguments=_parse_arguments(entry["arguments"]),
                                    ),
                                )
                            tool_buf.clear()
                        yield LLMStreamEvent(kind="done", usage=usage)
                # 埋点：正常完成（消费完整流）时记录延迟与 token 用量
                LLM_LATENCY.labels("openai_compat").observe(time.perf_counter() - start)
                if usage:
                    TOKEN_USAGE.labels("prompt").inc(usage.get("prompt_tokens", 0))
                    TOKEN_USAGE.labels("completion").inc(usage.get("completion_tokens", 0))
                break

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> str:
        """非流式便捷方法：聚合文本增量；纯工具调用响应返回空串，调用方需自行处理。"""
        parts: list[str] = []
        async for ev in self.chat_stream(messages, tools):
            if ev.delta:
                parts.append(ev.delta)
        return "".join(parts)


class LLMNotConfiguredError(RuntimeError):
    """LLM 配置缺失（JARVIS_LLM_BASE_URL / JARVIS_LLM_API_KEY 未设置）时抛出。

    与 RuntimeError 的区别：上层（chat router 的 SSE 分支）按类型识别
    「未配置」这一已知状态，向用户下发可行动文案，而非通用占位。
    """


def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    if not settings.llm_configured:
        raise LLMNotConfiguredError("JARVIS_LLM_BASE_URL / JARVIS_LLM_API_KEY 未配置")
    return OpenAICompatProvider()
