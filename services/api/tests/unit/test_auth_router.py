import time

import fakeredis.aioredis
import jwt as pyjwt
import pytest
from fakes import FakeResult, FakeSession, make_refresh_token, make_user
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.db import get_db_session
from app.core.security import create_access_token, decode_access_token
from app.main import app
from app.modules.admin.models import AuditLog


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    """M5-5 起 login 走限流：每个用例替换为独立的 FakeRedis，避免触碰真实 Redis。"""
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


@pytest.fixture
def client(make_client):
    fake = FakeSession(users=[make_user()])
    return make_client(fake), fake


def test_login_returns_token_pair(client):
    api, fake = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.com", "password": "password123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert decode_access_token(body["access_token"])["tenant_id"] == "t1"
    # M5-1 起 write_audit 生效：login 落 refresh token + audit log 各一条；
    # 按类型计数而非精确总数，避免后续埋点新增破坏断言（M-7）
    assert sum(1 for o in fake.added if isinstance(o, AuditLog)) == 1


def test_login_wrong_password_returns_401(client):
    api, _ = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.com", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_login_wrong_password_writes_failed_audit(client):
    """M5-2：密码错误（user 存在）落 auth.login_failed 审计一条，再 raise。"""
    api, fake = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.com", "password": "wrong-password"},
    )
    assert resp.status_code == 401
    audits = [o for o in fake.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    assert audits[0].action == "auth.login_failed"
    assert audits[0].actor_id == "u1"
    assert audits[0].detail == {"email": "admin@acme.com"}


def test_login_unknown_user_returns_401(make_client):
    api = make_client(FakeSession(users=[]))
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "nobody@x.com", "password": "password123"},
    )
    assert resp.status_code == 401


def test_login_unknown_user_writes_no_audit(make_client):
    """M5-2：未知邮箱 user 不存在——AuditLog tenant_id/actor_id 为 FK NOT NULL，
    无法写审计（FK 约束），保持 log.warning 即可。"""
    fake = FakeSession(users=[])
    api = make_client(fake)
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "nobody@x.com", "password": "password123"},
    )
    assert resp.status_code == 401
    assert not any(isinstance(o, AuditLog) for o in fake.added)


def test_login_rejects_malformed_email(client):
    api, _ = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": "password123"},
    )
    assert resp.status_code == 422


def test_login_401_responses_are_identical_for_unknown_email_and_wrong_password(make_client):
    unknown = make_client(FakeSession(users=[]))
    unknown_resp = unknown.post(
        "/api/v1/auth/login",
        json={"email": "unknown@x.com", "password": "password123"},
    )
    known = make_client(FakeSession(users=[make_user()]))
    wrong_resp = known.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.com", "password": "wrong-password"},
    )
    assert unknown_resp.status_code == wrong_resp.status_code == 401
    assert unknown_resp.text == wrong_resp.text


def test_refresh_rejects_unknown_token(make_client):
    api = make_client(FakeSession(users=[make_user()]))
    resp = api.post("/api/v1/auth/refresh", json={"refresh_token": "bogus-token"})
    assert resp.status_code == 401


def test_refresh_rotates_old_token(client):
    api, fake = client
    raw = "raw-refresh-value"
    old = make_refresh_token(raw)
    fake.tokens.append(old)
    resp = api.post("/api/v1/auth/refresh", json={"refresh_token": raw})
    assert resp.status_code == 200
    assert old.revoked_at is not None
    assert decode_access_token(resp.json()["access_token"])["tenant_id"] == "t1"


def test_refresh_writes_audit_log(client):
    """M5-2：刷新成功写 auth.refresh 审计一条（与新 refresh token 同事务）。"""
    api, fake = client
    raw = "raw-refresh-audit"
    fake.tokens.append(make_refresh_token(raw))
    resp = api.post("/api/v1/auth/refresh", json={"refresh_token": raw})
    assert resp.status_code == 200
    audits = [o for o in fake.added if isinstance(o, AuditLog)]
    assert len(audits) == 1
    assert audits[0].action == "auth.refresh"
    assert audits[0].actor_id == "u1"
    assert audits[0].resource_id == "u1"


def test_refresh_with_garbage_access_token_does_not_crash(make_client, monkeypatch):
    """M5-2：刷新成功后 pair.access_token 是垃圾 JWT → 解码防御性失败，不写审计、
    不 500——refresh 是外部可控入口，解码失败不得击穿成 500。"""
    from app.modules.auth.schemas import TokenPair
    from app.modules.auth.service import AuthService

    class _PairService:
        async def refresh(self, session, refresh_token):
            return TokenPair(
                access_token="garbage-not-a-jwt",
                refresh_token="new-raw-token",
            )

    # 路由内 `AuthService()` 解析自 service 模块的导入——打桩其定义处
    monkeypatch.setattr(AuthService, "refresh", _PairService.refresh)
    fake = FakeSession(users=[make_user()])
    api = make_client(fake)
    resp = api.post("/api/v1/auth/refresh", json={"refresh_token": "anything"})
    assert resp.status_code == 200
    assert resp.json()["access_token"] == "garbage-not-a-jwt"
    # 垃圾 access token 解码失败 → payload=None → 不写 auth.refresh 审计
    assert not any(isinstance(o, AuditLog) for o in fake.added)


def test_me_returns_401_when_user_missing(make_client):
    """/me：token 有效但用户已不存在 → 401 user missing（不泄漏用户状态差异）。"""

    class _VanishingSession(FakeSession):
        """第一次 execute（get_current_user）返回用户；第二次（/me 内）返回空。"""

        def __init__(self):
            super().__init__(users=[make_user()])
            self.calls = 0

        async def execute(self, stmt):
            self.calls += 1
            if self.calls >= 2:
                return FakeResult([])
            return await super().execute(stmt)

    token = create_access_token("t1", "u1", "admin")
    api = make_client(_VanishingSession())
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "user missing"


def test_logout_revokes_token(client):
    api, fake = client
    raw = "raw-logout-value"
    old = make_refresh_token(raw)
    fake.tokens.append(old)
    resp = api.post("/api/v1/auth/logout", json={"refresh_token": raw})
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert old.revoked_at is not None


def test_me_returns_current_user(client):
    api, _ = client
    token = create_access_token("t1", "u1", "admin")
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "admin@acme.com"
    assert body["display_name"] == "Admin"
    assert body["role"] == "admin"
    assert body["tenant_id"] == "t1"


def test_me_rejects_garbage_token(client):
    api, _ = client
    resp = api.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert resp.status_code == 401


def test_me_rejects_token_without_user_id(make_client):
    settings = get_settings()
    now = int(time.time())
    token = pyjwt.encode(
        {
            "type": "access", "tenant_id": "t1", "role": "admin",
            "iat": now, "exp": now + 3600,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    api = make_client(FakeSession(users=[make_user()]))
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_me_rejects_expired_token(client):
    api, _ = client
    settings = get_settings()
    expired = pyjwt.encode(
        {
            "type": "access", "tenant_id": "t1", "user_id": "u1",
            "role": "admin", "iat": 0, "exp": 0,
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert resp.status_code == 401


def test_me_requires_bearer_header(client):
    api, _ = client
    assert api.get("/api/v1/auth/me").status_code == 401


def test_me_rejects_unknown_user(make_client):
    token = create_access_token("t1", "u1", "admin")
    api = make_client(FakeSession(users=[]))
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_me_rejects_inactive_user(make_client):
    token = create_access_token("t1", "u1", "admin")
    api = make_client(FakeSession(users=[make_user(is_active=False)]))
    resp = api.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def _pin_rate_limit_clock(monkeypatch):
    """固定限流时钟：固定窗口按秒取整，不 pin 则 t=59.99/t=60.01 两次调用
    落入不同窗口 → 429 用例 0.1–0.5% 概率偶发 flaky。"""
    monkeypatch.setattr("app.core.limiter.time.time", lambda: 1_700_000_000)


def test_login_429_when_rate_limited(make_client, monkeypatch):
    """M5-5：登录限流真实触发 429（阈值压到 1/分钟，不依赖默认值 5）。"""
    # 只影响调用点内 `from app.core.config import get_settings` 的 limiter；
    # security 模块持有原引用，token 签发/校验不受影响。
    monkeypatch.setattr(
        "app.core.config.get_settings", lambda: Settings(rate_limit_login=1)
    )
    _pin_rate_limit_clock(monkeypatch)
    api = make_client(FakeSession(users=[make_user()]))
    payload = {"email": "admin@acme.com", "password": "password123"}
    resp1 = api.post("/api/v1/auth/login", json=payload)
    assert resp1.status_code == 200  # 未超限正常走
    assert resp1.headers.get("Retry-After") is None
    resp = api.post("/api/v1/auth/login", json=payload)
    assert resp.status_code == 429
    assert resp.json()["detail"] == "请求过于频繁，请稍后再试"
    assert resp.headers.get("Retry-After") == "60"


def test_login_429_email_buckets_are_independent(make_client, monkeypatch):
    """M5-5：限流 key 含 email——同一 IP 不同邮箱独立计数（NAT 场景不误伤）。"""
    monkeypatch.setattr(
        "app.core.config.get_settings", lambda: Settings(rate_limit_login=1)
    )
    _pin_rate_limit_clock(monkeypatch)
    users = [
        make_user(email="admin@acme.com"),
        make_user(id="u2", email="bob@acme.com"),
    ]
    api = make_client(FakeSession(users=users))
    alice = {"email": "admin@acme.com", "password": "password123"}
    bob = {"email": "bob@acme.com", "password": "password123"}
    assert api.post("/api/v1/auth/login", json=alice).status_code == 200  # alice 打满配额
    # limit=1 下 bob 首次请求仍 200 → 桶独立，alice 的配额不影响 bob
    assert api.post("/api/v1/auth/login", json=bob).status_code == 200
    assert api.post("/api/v1/auth/login", json=alice).status_code == 429
