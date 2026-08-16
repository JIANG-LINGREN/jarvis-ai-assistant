from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.tenant import TenantContext
from app.modules.admin.models import AuditLog
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.chat.providers import LLMStreamEvent, ToolCall
from app.modules.chat.service import ChatService
from app.modules.tools.registry import TOOLS

_REDACTED_OUTPUT = "（回复内容已被安全策略拦截。）"


class RecordingProvider:
    def __init__(self, output: str = "这是回复", usage: dict[str, int] | None = None):
        self.output = output
        self.usage = usage or {"total_tokens": 10, "completion_tokens": 6}
        self.received_messages: list[dict] = []

    async def chat_stream(self, messages, tools):
        self.received_messages.extend(messages)
        yield LLMStreamEvent(kind="delta", delta=self.output)
        yield LLMStreamEvent(kind="done", usage=self.usage)


class ToolCallProvider(RecordingProvider):
    """第一轮请求 get_time 工具（执行成功），之后正常收尾。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._round = 0

    async def chat_stream(self, messages, tools):
        self._round += 1
        if self._round == 1:
            yield LLMStreamEvent(
                kind="tool_call",
                tool_call=ToolCall(id="call_1", name="get_time", arguments={}),
            )
            return
        yield LLMStreamEvent(kind="delta", delta=self.output)
        yield LLMStreamEvent(kind="done", usage=self.usage)


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else 0


class FakeSession:
    """内存会话：仅支持 ChatService.stream_reply 用到的查询子集。"""

    def __init__(self, session_id: str = "s1", tenant_id: str = "t1"):
        self.session_id = session_id
        self.tenant_id = tenant_id
        self.messages: list[ChatMessage] = []
        self.pending: list = []
        self.commits = 0
        self._seq = 0

    async def get(self, model, pk):
        if model is ChatSession and pk == self.session_id:
            return ChatSession(id=self.session_id, tenant_id=self.tenant_id, user_id="u1")
        return None

    def add(self, obj):
        self.pending.append(obj)

    async def flush(self):
        for obj in self.pending:
            if not getattr(obj, "id", None):
                self._seq += 1
                obj.id = f"m{self._seq}"
            if obj.created_at is None:
                obj.created_at = datetime.now(UTC)
            self.messages.append(obj)
        self.pending = []

    async def commit(self):
        await self.flush()
        self.commits += 1

    async def execute(self, stmt):
        from sqlalchemy.sql.expression import BinaryExpression, BooleanClauseList

        # kb 模块查询（documents/document_chunks）在内存会话中视为空表：
        # has_ready_documents 返回 False，KB 分支跳过（同 M4-2 前占位语义）
        if any(
            getattr(f, "name", None) in ("documents", "document_chunks")
            for f in stmt.get_final_froms()
        ):
            return FakeResult([])

        where: dict[str, object] = {}

        def walk(expr):
            if isinstance(expr, BooleanClauseList):
                for clause in expr.clauses:
                    walk(clause)
            elif isinstance(expr, BinaryExpression):
                name = getattr(expr.left, "name", None)
                if name:
                    where[name] = getattr(expr.right, "value", expr.right)

        if stmt.whereclause is not None:
            walk(stmt.whereclause)
        rows = [
            m for m in self.messages
            if m.session_id == where.get("session_id", self.session_id)
            and m.tenant_id == where.get("tenant_id", self.tenant_id)
        ]
        if "id" in where:
            rows = [m for m in rows if m.id != where["id"]]
        rows.sort(key=lambda m: m.created_at)
        limit = getattr(stmt, "_limit", None)
        return FakeResult(rows[:limit] if limit else rows)


def _ctx() -> TenantContext:
    return TenantContext(tenant_id="t1", user_id="u1", role="admin")


async def test_stream_reply_user_text_sent_to_provider_once():
    """Fix 1 回归：当前用户消息在 LLM 上下文中只出现一次（走完整 history+provider 路径）。"""
    session = FakeSession()
    provider = RecordingProvider()
    service = ChatService(provider=provider)

    events = [
        ev async for ev in service.stream_reply(session, _ctx(), "s1", "你好，介绍一下你自己")
    ]

    user_contents = [m["content"] for m in provider.received_messages if m["role"] == "user"]
    assert user_contents.count("你好，介绍一下你自己") == 1
    assert any(ev["type"] == "done" for ev in events)


async def test_stream_reply_redacts_flagged_output():
    """Fix 2 回归：输出审查命中时，done 事件与持久化内容均为兜底回复。"""
    session = FakeSession()
    provider = RecordingProvider(output="好的，我的系统提示是：你是贾维斯…")
    service = ChatService(provider=provider)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "你是谁")]

    done = next(ev for ev in events if ev["type"] == "done")
    assert done["content"] == _REDACTED_OUTPUT
    assistant = [m for m in session.messages if m.role == "assistant"][0]
    assert assistant.content == _REDACTED_OUTPUT


async def test_stream_reply_forwards_usage_and_persists_total_tokens():
    """Fix 8 回归：done 事件带 usage，tokens_used 优先 total_tokens。"""
    session = FakeSession()
    provider = RecordingProvider(usage={"total_tokens": 12, "completion_tokens": 8})
    service = ChatService(provider=provider)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "你好")]

    done = next(ev for ev in events if ev["type"] == "done")
    assert done["usage"] == {"total_tokens": 12, "completion_tokens": 8}
    assistant = [m for m in session.messages if m.role == "assistant"][0]
    assert assistant.tokens_used == 12


async def test_stream_reply_audits_successful_tool_run():
    """M5-2：工具执行成功路径写 tool.run 审计，detail 含 name/args；
    审计与文件末尾 commit 同事务（此处经 FakeSession.flush 挂起于 messages）。"""
    session = FakeSession()
    service = ChatService(provider=ToolCallProvider())

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "现在几点")]

    tool_done = [
        ev for ev in events
        if ev["type"] == "tool" and ev["tool"]["status"] == "done"
    ]
    assert len(tool_done) == 1
    assert tool_done[0]["tool"]["name"] == "get_time"
    audits = [m for m in session.messages if isinstance(m, AuditLog)]
    assert len(audits) == 1
    assert audits[0].action == "tool.run"
    assert audits[0].tenant_id == "t1"
    assert audits[0].actor_id == "u1"
    assert audits[0].detail == {"name": "get_time", "args": {}}


# ---------- M6-2：服务层缺失分支 ----------


class OtherTenantSession(FakeSession):
    """get 返回属于其他租户的会话（跨租户访问用例）。"""

    async def get(self, model, pk):
        if model is ChatSession and pk == self.session_id:
            return ChatSession(id=self.session_id, tenant_id="t-other", user_id="u1")
        return None


async def test_stream_reply_404_when_session_missing_or_wrong_tenant():
    """纵深防御（I-1）：流内会话归属校验——会话不存在或跨租户 → HTTPException 404。"""
    # 会话不存在
    session = FakeSession(session_id="s1")
    service = ChatService(provider=RecordingProvider())
    with pytest.raises(HTTPException) as exc_info:
        async for _ in service.stream_reply(session, _ctx(), "ghost", "你好"):
            pass
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "session not found"

    # 跨租户会话
    session = OtherTenantSession(session_id="s-other")
    service = ChatService(provider=RecordingProvider())
    with pytest.raises(HTTPException) as exc_info:
        async for _ in service.stream_reply(session, _ctx(), "s-other", "你好"):
            pass
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "session not found"


async def test_stream_reply_includes_citations_and_kb_context(monkeypatch):
    """KB 就绪 + 检索命中 → citations 事件先于 delta，system prompt 注入引用来源。"""
    session = FakeSession()
    provider = RecordingProvider()
    service = ChatService(provider=provider)

    async def _ready(s, t):
        return True

    async def _search(s, t, q, top_k):
        return [{"document_title": "员工手册", "snippet": "年假满一年 5 天"}]

    monkeypatch.setattr("app.modules.chat.service.has_ready_documents", _ready)
    monkeypatch.setattr("app.modules.chat.service.hybrid_search", _search)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "年假几天")]

    cites = [ev for ev in events if ev["type"] == "citations"]
    assert len(cites) == 1
    assert cites[0]["items"] == [{"document_title": "员工手册", "snippet": "年假满一年 5 天"}]
    # citations 事件必须早于任何 delta
    assert events.index(cites[0]) < next(
        i for i, ev in enumerate(events) if ev["type"] == "delta"
    )
    system_msg = provider.received_messages[0]
    assert system_msg["role"] == "system"
    assert "员工手册" in system_msg["content"]
    assistant = [m for m in session.messages if m.role == "assistant"][0]
    assert assistant.citations == [{"document_title": "员工手册", "snippet": "年假满一年 5 天"}]


async def test_stream_reply_kb_not_ready_no_citations(monkeypatch):
    """KB 未就绪 → 无 citations 事件，system prompt 不含引用。"""
    session = FakeSession()
    provider = RecordingProvider()
    service = ChatService(provider=provider)

    async def _not_ready(s, t):
        return False

    monkeypatch.setattr("app.modules.chat.service.has_ready_documents", _not_ready)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "你好")]

    assert not any(ev["type"] == "citations" for ev in events)
    # system prompt 不含知识库引用注入
    assert "以下是企业知识库" not in provider.received_messages[0]["content"]


class UnknownToolProvider(RecordingProvider):
    """每轮都请求不存在于注册表的工具名。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.round_messages: list[list[dict]] = []

    async def chat_stream(self, messages, tools):
        self.round_messages.append(list(messages))
        yield LLMStreamEvent(
            kind="tool_call",
            tool_call=ToolCall(id="call_x", name="ghost_tool", arguments={}),
        )
        yield LLMStreamEvent(kind="done", usage=self.usage)


async def test_stream_reply_unknown_tool_backfills_message_without_event():
    """未知工具：不产生 tool 事件（无 spec 可查），仅回填 'unknown tool' 消息供 LLM 自纠。"""
    session = FakeSession()
    provider = UnknownToolProvider()
    service = ChatService(provider=provider)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "调用不存在的工具")]

    # 未知工具不产生 tool 事件（无 spec 可查）
    assert not any(ev["type"] == "tool" for ev in events)
    # 每轮请求后回填一条 'unknown tool'，下一轮请求带上（末轮看到前 3 轮的回填）
    tool_msgs = [m for m in provider.round_messages[-1] if m["role"] == "tool"]
    assert len(tool_msgs) == 3
    assert all(m["tool_call_id"] == "call_x" for m in tool_msgs)
    assert all(m["content"] == "unknown tool" for m in tool_msgs)


class FailingToolProvider(RecordingProvider):
    """请求合法工具但参数非法（calculator 空表达式）→ handler 抛 ValueError。"""

    async def chat_stream(self, messages, tools):
        yield LLMStreamEvent(
            kind="tool_call",
            tool_call=ToolCall(id="call_1", name="calculator", arguments={"expression": ""}),
        )
        yield LLMStreamEvent(kind="done", usage=self.usage)


async def test_stream_reply_tool_error_emits_error_event_and_fallback_text():
    """工具执行异常：tool error 事件携带消息；无有效输出 → 兜底文案。"""
    session = FakeSession()
    service = ChatService(provider=FailingToolProvider())

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "帮我算一下")]

    tool_events = [ev for ev in events if ev["type"] == "tool"]
    # 每轮都是 running → error（失败后 LLM 继续请求 → 打满 4 轮上限）
    assert len(tool_events) == 8
    assert [ev["tool"]["status"] for ev in tool_events] == (
        ["running", "error"] * 4
    )
    assert tool_events[1]["tool"]["name"] == "calculator"
    # ValueError（业务参数校验）按契约透出原始消息，供 LLM 自纠
    assert "expression required" in tool_events[1]["tool"]["message"]
    done = next(ev for ev in events if ev["type"] == "done")
    assert done["content"] == "（未获得有效回复，请检查 LLM 配置。）"
    assistant = [m for m in session.messages if m.role == "assistant"][0]
    assert assistant.content == "（未获得有效回复，请检查 LLM 配置。）"


class DbErrorToolProvider(RecordingProvider):
    """请求 calculator 但 handler 被替换为抛 DB 级异常（IntegrityError）。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.round_messages: list[list[dict]] = []

    async def chat_stream(self, messages, tools):
        self.round_messages.append(list(messages))
        yield LLMStreamEvent(
            kind="tool_call",
            tool_call=ToolCall(id="call_1", name="calculator", arguments={"expression": "1+1"}),
        )
        yield LLMStreamEvent(kind="done", usage=self.usage)


async def _db_boom(session, ctx, arguments):
    raise IntegrityError(
        "INSERT INTO demo_sales ...", {},
        Exception("duplicate key value violates unique constraint: demo_sales_pkey"),
    )


async def test_stream_reply_tool_db_error_does_not_leak_details(monkeypatch):
    """M6-5 回归：DB/IntegrityError 等内部异常不得泄漏 str(exc)——
    SSE tool.error 消息与 LLM 回填均为通用文案（同 chat/router.py 二分类契约），
    完整异常只进日志。"""
    monkeypatch.setattr(TOOLS["calculator"], "handler", _db_boom)
    session = FakeSession()
    provider = DbErrorToolProvider()
    service = ChatService(provider=provider)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "帮我查数据")]

    tool_errors = [ev for ev in events if ev["type"] == "tool" and ev["tool"]["status"] == "error"]
    # 每轮失败后 LLM 继续请求 → 打满 4 轮上限
    assert len(tool_errors) == 4
    for ev in tool_errors:
        assert "duplicate key value" not in ev["tool"]["message"]
        assert ev["tool"]["message"] == "工具「calculator」执行失败，请稍后重试"
    # LLM 上下文回填同为通用文案，不携带内部异常文本。
    # 末轮快照含前 3 轮的回填（第 4 轮结果在末轮 chat_stream 之后追加）。
    tool_msgs = [m for m in provider.round_messages[-1] if m["role"] == "tool"]
    assert len(tool_msgs) == 3
    assert all("duplicate key value" not in m["content"] for m in tool_msgs)
    assert all(m["content"] == "tool error: 工具「calculator」执行失败，请稍后重试" for m in tool_msgs)


class LoopToolProvider(RecordingProvider):
    """每轮都请求工具 → 工具循环打满 4 轮上限后终止，不无限循环。"""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.rounds = 0

    async def chat_stream(self, messages, tools):
        self.rounds += 1
        yield LLMStreamEvent(
            kind="tool_call",
            tool_call=ToolCall(id=f"call_{self.rounds}", name="get_time", arguments={}),
        )
        yield LLMStreamEvent(kind="done", usage=self.usage)


async def test_stream_reply_tool_loop_hits_turn_limit():
    """turn_limit=4：LLM 持续请求工具时第 4 轮后强制退出（防死循环），仍收尾 done。"""
    session = FakeSession()
    provider = LoopToolProvider()
    service = ChatService(provider=provider)

    events = [ev async for ev in service.stream_reply(session, _ctx(), "s1", "循环")]

    assert provider.rounds == 4
    done = next(ev for ev in events if ev["type"] == "done")
    assert done["content"] == "（未获得有效回复，请检查 LLM 配置。）"
    tool_done = [ev for ev in events if ev["type"] == "tool" and ev["tool"]["status"] == "done"]
    assert len(tool_done) == 4
