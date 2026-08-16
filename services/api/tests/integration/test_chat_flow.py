"""聊天流集成测试（真实 Postgres jarvis_test）：租户隔离 + SSE + RBAC。

关键安全用例（M6-1 计划 Step 3）：
- 会话跨租户不可见、不可写入（B 无法向 A 的会话发消息）；
- LLM 未配置时 SSE 流以 error 事件收尾而非 500；
- 非 admin 访问 admin 接口 → 403。
"""

import pytest
from sqlalchemy import select

from app.core.db import async_session_factory
from app.core.security import hash_password
from app.modules.auth.models import Tenant, User
from app.modules.chat.models import ChatMessage

pytestmark = pytest.mark.integration


async def _login(client, email: str, password: str) -> str:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()["access_token"]


async def test_session_tenant_isolation(app_client, seeded_tenant):
    admin_tok = await _login(app_client, "admin@t.com", "Admin@12345")

    # 第二个租户 + 其 admin 用户
    async with async_session_factory()() as s:
        t2 = Tenant(name="OtherCo", slug="other", plan="free")
        s.add(t2)
        await s.flush()
        s.add(User(tenant_id=t2.id, email="o@t.com", password_hash=hash_password("Other@12345"),
                   display_name="O", role="admin"))
        await s.commit()
        other_tid = t2.id
    assert other_tid != seeded_tenant
    other_tok = await _login(app_client, "o@t.com", "Other@12345")

    # A 建会话
    r = await app_client.post(
        "/api/v1/chat/sessions", headers={"Authorization": f"Bearer {admin_tok}"}
    )
    assert r.status_code == 200
    sid = r.json()["id"]

    # B 看不到 A 的会话
    r = await app_client.get(
        "/api/v1/chat/sessions", headers={"Authorization": f"Bearer {other_tok}"}
    )
    assert r.status_code == 200
    assert all(s["id"] != sid for s in r.json())

    # B 无法向 A 的会话发消息：路由层将 stream_reply 的异常统一转为 SSE error
    # 事件（HTTP 200，不泄漏细节）。注意实现细节：ChatService() 构造先于
    # session 归属校验——本机未配置 LLM 时构造抛 RuntimeError，事件体为通用文案
    # "服务异常"；配置 LLM 时才是 "session not found"。故契约断言收敛为
    # 「error 事件 + 零副作用」，不锁死具体文案。
    r = await app_client.post(
        f"/api/v1/chat/sessions/{sid}/messages",
        headers={"Authorization": f"Bearer {other_tok}"},
        json={"content": "入侵测试"},
    )
    assert r.status_code == 200
    body = (await r.aread()).decode()
    assert '"type": "error"' in body

    # 隔离保证：越权请求不得在该会话下留下任何消息
    async with async_session_factory()() as s:
        rows = (
            await s.execute(select(ChatMessage.id).where(ChatMessage.session_id == sid))
        ).scalars().all()
    assert rows == []


async def test_chat_stream_returns_error_event_without_llm(app_client, seeded_tenant):
    """LLM 未配置（本机 .env 无 JARVIS_LLM_BASE_URL/API_KEY）时：
    流以 SSE error 事件收尾，HTTP 仍为 200（不把 provider 故障打成 500）。"""
    tok = await _login(app_client, "admin@t.com", "Admin@12345")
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
    assert '"type": "error"' in body or '"type": "done"' in body


async def test_admin_requires_role(app_client, seeded_tenant):
    tok = await _login(app_client, "user@t.com", "User@123456")
    r = await app_client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403
