import fakeredis.aioredis
import pytest
from fakes import FakeSession, make_user
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import get_db_session
from app.core.security import create_access_token
from app.main import app
from app.modules.chat import router as chat_router
from app.modules.chat.models import ChatSession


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
