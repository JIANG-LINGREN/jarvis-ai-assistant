"""聊天流集成测试（真实 Postgres jarvis_test）：租户隔离 + SSE + RBAC。

关键安全用例（M6-1 计划 Step 3 + I-1 修正）：
- 会话跨租户不可见、不可写：B 向 A 的会话发消息 → HTTP 404（pre-stream
  归属校验先于 provider 构造执行，与 LLM 是否配置无关）；
- SSE 流在假 provider 下以 done 事件收尾（不发真实外部调用）；
- 非 admin 访问 admin 接口 → 403。
"""

import pytest
from sqlalchemy import select

from app.core.db import async_session_factory
from app.modules.chat.models import ChatMessage
from app.modules.chat.providers import LLMStreamEvent

pytestmark = pytest.mark.integration


class _FakeProvider:
    """最小假 provider：直接 done 事件，零外部调用。"""

    async def chat_stream(self, messages, tools):
        yield LLMStreamEvent(kind="done", usage=None)

    async def chat(self, messages, tools):
        return ""


async def test_session_tenant_isolation(app_client, seeded_tenant, login, make_second_tenant):
    admin_tok = await login(app_client, "admin@t.com", "Admin@12345")

    # 第二个租户 + 其 admin 用户
    other_tid, other_headers = await make_second_tenant(email="o@t.com", password="Other@12345")
    assert other_tid != seeded_tenant

    # A 建会话
    r = await app_client.post(
        "/api/v1/chat/sessions", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert r.status_code == 200
    sid = r.json()["id"]

    # B 看不到 A 的会话
    r = await app_client.get("/api/v1/chat/sessions", headers=other_headers)
    assert r.status_code == 200
    assert all(s["id"] != sid for s in r.json())

    # B 向 A 的会话发消息 → HTTP 404（I-1：pre-stream 归属校验在 provider
    # 构造之前短路，本断言在有/无 LLM 配置的环境下均成立）
    r = await app_client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers=other_headers,
        json={"content": "入侵测试"},
    )
    assert r.status_code == 404

    # 隔离保证：越权请求不得在该会话下留下任何消息
    async with async_session_factory()() as s:
        rows = (
            await s.execute(select(ChatMessage.id).where(ChatMessage.session_id == sid))
        ).scalars().all()
    assert rows == []


async def test_chat_stream_done_event_with_fake_provider(
    app_client, seeded_tenant, login, monkeypatch
):
    """SSE 流以 done 事件收尾：monkeypatch 假 provider（不发真实外部调用），
    断言环境无关、无 500/error 分支。
    """
    monkeypatch.setattr(
        "app.modules.chat.service.get_llm_provider",
        lambda: _FakeProvider(),
    )
    tok = await login(app_client, "admin@t.com", "Admin@12345")
    r = await app_client.post(
        "/api/v1/chat/sessions", headers={"Authorization": f"Bearer {tok}"}
    )
    assert r.status_code == 200
    sid = r.json()["id"]

    r = await app_client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers={"Authorization": f"Bearer {tok}"},
        json={"content": "你好"},
    )
    assert r.status_code == 200
    body = (await r.aread()).decode()
    assert '"type": "done"' in body

    # 流完整走完：用户消息与兜底助手回复均已落库
    async with async_session_factory()() as s:
        msgs = (
            await s.execute(
                select(ChatMessage.role).where(ChatMessage.session_id == sid)
            )
        ).scalars().all()
    assert msgs == ["user", "assistant"]


async def test_admin_requires_role(app_client, seeded_tenant, login):
    tok = await login(app_client, "user@t.com", "User@123456")
    r = await app_client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
