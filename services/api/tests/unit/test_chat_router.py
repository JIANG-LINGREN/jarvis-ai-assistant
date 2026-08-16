from datetime import UTC, datetime

import fakeredis.aioredis
import pytest
from fastapi import HTTPException
from fakes import FakeSession, make_user
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import get_db_session
from app.core.security import create_access_token
from app.main import app
from app.modules.chat import router as chat_router
from app.modules.chat.models import ChatMessage, ChatSession


@pytest.fixture
def fake_redis(monkeypatch):
    """替换 get_redis 为独立 FakeRedis，避免触碰真实 Redis（M5-5）。"""
    redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.core.redis.get_redis", lambda: redis)
    return redis


@pytest.fixture
def make_client():
    def _make(fake: FakeSession) -> TestClient:
        app.dependency_overrides[get_db_session] = lambda: fake
        return TestClient(app)

    yield _make
    app.dependency_overrides.clear()


def test_send_message_429_when_rate_limited(make_client, fake_redis, monkeypatch):
    """M5-5：对话限流真实触发 429（阈值压到 1/分钟，不依赖默认值 30）。"""
    # 只影响 limiter 调用点的 settings；security 模块持有原引用不受影响。
    monkeypatch.setattr(
        "app.core.config.get_settings", lambda: Settings(rate_limit_chat=1)
    )
    # 桩掉 LLM 服务：正常路径下发 done 事件即可，避免真实 provider/DB 依赖。
    class _StubService:
        async def stream_reply(self, session, ctx, session_id, content):
            yield {"type": "done"}

    monkeypatch.setattr(chat_router, "ChatService", _StubService)

    # I-1：pre-stream 归属校验要求 fake 中有属于当前用户的会话（否则 404）
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(id="s1", tenant_id="t1", user_id="u1")],
    ))
    # token 必须先于 pin 时钟签发：pyjwt 用真实时钟校验 exp/iat，
    # pin 后的 iat 会落在过去 → 判过期 401
    token = create_access_token("t1", "u1", "admin")
    # 固定限流时钟，避免窗口边界（59.99/60.01）偶发 flaky
    monkeypatch.setattr("app.core.limiter.time.time", lambda: 1_700_000_000)
    headers = {"Authorization": f"Bearer {token}"}
    resp1 = api.post(
        "/api/v1/chat/sessions/s1/messages",
        headers=headers,
        json={"content": "hi"},
    )
    assert resp1.status_code == 200  # 未超限正常走 SSE 流
    assert "done" in resp1.text
    resp2 = api.post(
        "/api/v1/chat/sessions/s1/messages",
        headers=headers,
        json={"content": "hi"},
    )
    assert resp2.status_code == 429
    assert resp2.json()["detail"] == "对话过于频繁，请稍后再试"
    # 429 必须携带 Retry-After（与 login 限流一致，客户端据此展示重试等待）
    assert resp2.headers.get("Retry-After") == "60"


def test_send_message_cross_tenant_404_before_provider(make_client, fake_redis):
    """I-1：pre-stream 归属校验先于 provider 构造——跨租户/不存在会话 → HTTP 404。

    故意不 monkeypatch provider：404 在校验处短路，ChatService() 根本不会被
    构造，因此本测试在有/无 LLM 配置的环境下结果一致（不会因 provider 构造
    RuntimeError 退化成 SSE error 事件）。
    """
    token = create_access_token("t1", "u1", "admin")
    headers = {"Authorization": f"Bearer {token}"}

    # 跨租户会话：fake 中该会话属于另一 tenant → 404
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(id="s1", tenant_id="t-other", user_id="u1")],
    ))
    resp = api.post(
        "/api/v1/chat/sessions/s1/messages", headers=headers, json={"content": "hi"}
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "session not found"

    # 会话不存在 → 同样 404（无 LLM 时也成立：校验发生在 provider 之前）
    api = make_client(FakeSession(users=[make_user()]))
    resp = api.post(
        "/api/v1/chat/sessions/ghost/messages", headers=headers, json={"content": "hi"}
    )
    assert resp.status_code == 404


def test_create_session_returns_new_session(make_client, fake_redis):
    api = make_client(FakeSession(users=[make_user()]))
    token = create_access_token("t1", "u1", "admin")
    resp = api.post(
        "/api/v1/chat/sessions",
        headers={"Authorization": f"Bearer {token}"},
        json={},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "s-new"  # FakeSession.flush 派发的 id
    assert body["title"] == "新会话"
    assert body["created_at"] is not None


def test_list_sessions_returns_owned_sessions(make_client, fake_redis):
    created = datetime.now(UTC)
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(
            id="s1", tenant_id="t1", user_id="u1",
            title="我的会话", created_at=created, updated_at=created,
        )],
    ))
    token = create_access_token("t1", "u1", "admin")
    resp = api.get(
        "/api/v1/chat/sessions", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["id"] == "s1"
    assert body[0]["title"] == "我的会话"


def test_list_messages_returns_messages(make_client, fake_redis):
    created = datetime.now(UTC)
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(
            id="s1", tenant_id="t1", user_id="u1",
            title="t", created_at=created, updated_at=created,
        )],
        messages=[ChatMessage(
            id="m1", session_id="s1", tenant_id="t1",
            role="user", content="你好", created_at=created,
        )],
    ))
    token = create_access_token("t1", "u1", "admin")
    resp = api.get(
        "/api/v1/chat/sessions/s1/messages",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["content"] == "你好"
    assert body[0]["role"] == "user"


def test_send_message_streams_error_event_for_http_exception(make_client, fake_redis, monkeypatch):
    """流内抛 HTTPException → SSE error 事件带 detail，HTTP 层仍 200（SSE 语义）。"""

    class _FailingService:
        async def stream_reply(self, session, ctx, session_id, content):
            raise HTTPException(400, "工具参数错误")
            yield  # unreachable: 保持 async generator 协议（协议要求流式产出）

    monkeypatch.setattr(chat_router, "ChatService", _FailingService)
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(id="s1", tenant_id="t1", user_id="u1")],
    ))
    token = create_access_token("t1", "u1", "admin")
    resp = api.post(
        "/api/v1/chat/sessions/s1/messages",
        headers={"Authorization": f"Bearer {token}"},
        json={"content": "hi"},
    )
    assert resp.status_code == 200
    assert '"type": "error"' in resp.text
    assert "工具参数错误" in resp.text


def test_send_message_streams_generic_error_without_leak(make_client, fake_redis, monkeypatch):
    """流内未知异常 → SSE error 事件为通用文案（不泄漏 provider/SQL 细节）。"""

    class _BoomService:
        async def stream_reply(self, session, ctx, session_id, content):
            raise RuntimeError("llm crashed with secret detail")
            yield  # unreachable: 保持 async generator 协议

    monkeypatch.setattr(chat_router, "ChatService", _BoomService)
    api = make_client(FakeSession(
        users=[make_user()],
        sessions=[ChatSession(id="s1", tenant_id="t1", user_id="u1")],
    ))
    token = create_access_token("t1", "u1", "admin")
    resp = api.post(
        "/api/v1/chat/sessions/s1/messages",
        headers={"Authorization": f"Bearer {token}"},
        json={"content": "hi"},
    )
    assert resp.status_code == 200
    assert "服务异常，请稍后重试" in resp.text
    assert "secret detail" not in resp.text
