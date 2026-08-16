import time

import jwt as pyjwt
import pytest
from fakes import FakeSession, make_refresh_token, make_user
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import get_db_session
from app.core.security import create_access_token, decode_access_token
from app.main import app
from app.modules.admin.models import AuditLog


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
