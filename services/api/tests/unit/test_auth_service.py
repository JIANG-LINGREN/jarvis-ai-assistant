import pytest
from fakes import FakeSession, make_refresh_token, make_user
from fastapi import HTTPException

from app.core.security import decode_access_token
from app.modules.auth.schemas import TokenPair
from app.modules.auth.service import AuthService

pytestmark = pytest.mark.asyncio


async def test_login_success():
    session = FakeSession(users=[make_user()])
    svc = AuthService()
    pair = await svc.async_login(session, "t1", email="admin@acme.com", password="password123")
    assert isinstance(pair, TokenPair)
    payload = decode_access_token(pair.access_token)
    assert payload["tenant_id"] == "t1"
    assert payload["user_id"] == "u1"
    assert payload["role"] == "admin"
    assert len(session.added) == 1  # refresh token persisted


async def test_login_wrong_password():
    session = FakeSession(users=[make_user()])
    svc = AuthService()
    with pytest.raises(HTTPException) as exc:
        await svc.async_login(session, "t1", email="admin@acme.com", password="wrong-password")
    assert exc.value.status_code == 401


async def test_login_unknown_user():
    session = FakeSession(users=[])
    with pytest.raises(HTTPException) as exc:
        await AuthService().async_login(
            session, "t1", email="nobody@x.com", password="password123"
        )
    assert exc.value.status_code == 401


async def test_login_inactive_user():
    session = FakeSession(users=[make_user(is_active=False)])
    with pytest.raises(HTTPException) as exc:
        await AuthService().async_login(
            session, "t1", email="admin@acme.com", password="password123"
        )
    assert exc.value.status_code == 401


async def test_refresh_rotation():
    raw = "raw-refresh-token-value"
    user = make_user()
    old = make_refresh_token(raw, user_id=user.id)
    session = FakeSession(users=[user], tokens=[old])
    pair = await AuthService().refresh(session, raw)
    assert old.revoked_at is not None  # old token rotated
    assert len(session.added) == 1  # new refresh token issued
    payload = decode_access_token(pair.access_token)
    assert payload["tenant_id"] == "t1"
    assert payload["role"] == "admin"


async def test_refresh_rejects_unknown_token():
    session = FakeSession(users=[make_user()])
    with pytest.raises(HTTPException) as exc:
        await AuthService().refresh(session, "bogus-raw-token")
    assert exc.value.status_code == 401


async def test_refresh_rejects_inactive_user():
    raw = "raw-refresh-inactive"
    token = make_refresh_token(raw)
    session = FakeSession(users=[make_user(is_active=False)], tokens=[token])
    with pytest.raises(HTTPException) as exc:
        await AuthService().refresh(session, raw)
    assert exc.value.status_code == 401


async def test_logout_revokes_token():
    raw = "raw-logout-value"
    token = make_refresh_token(raw)
    session = FakeSession(tokens=[token])
    await AuthService().logout(session, raw)
    assert token.revoked_at is not None
