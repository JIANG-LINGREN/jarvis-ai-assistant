import jwt as pyjwt
import pytest
from fakes import FakeSession, make_refresh_token, make_user
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.db import get_db_session
from app.core.security import create_access_token, decode_access_token
from app.main import app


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
    assert len(fake.added) == 1  # refresh token persisted


def test_login_wrong_password_returns_401(client):
    api, _ = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "admin@acme.com", "password": "wrong-password"},
    )
    assert resp.status_code == 401


def test_login_unknown_user_returns_401(make_client):
    api = make_client(FakeSession(users=[]))
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "nobody@x.com", "password": "password123"},
    )
    assert resp.status_code == 401


def test_login_rejects_malformed_email(client):
    api, _ = client
    resp = api.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": "password123"},
    )
    assert resp.status_code == 422


def test_refresh_rotates_old_token(client):
    api, fake = client
    raw = "raw-refresh-value"
    old = make_refresh_token(raw)
    fake.tokens.append(old)
    resp = api.post("/api/v1/auth/refresh", json={"refresh_token": raw})
    assert resp.status_code == 200
    assert old.revoked_at is not None
    assert decode_access_token(resp.json()["access_token"])["tenant_id"] == "t1"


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
