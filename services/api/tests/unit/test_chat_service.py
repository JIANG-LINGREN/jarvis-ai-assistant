from datetime import UTC, datetime

from app.core.tenant import TenantContext
from app.modules.admin.models import AuditLog
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.chat.providers import LLMStreamEvent, ToolCall
from app.modules.chat.service import ChatService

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
