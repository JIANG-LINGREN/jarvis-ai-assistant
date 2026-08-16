import time

import jwt as pyjwt
import pytest

from app.core.config import Settings, get_settings
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_roundtrip():
    h = hash_password("S3cret!")
    assert h != "S3cret!"
    assert verify_password("S3cret!", h)
    assert not verify_password("wrong", h)


def test_access_token_roundtrip():
    token = create_access_token(tenant_id="t1", user_id="u1", role="admin")
    payload = decode_access_token(token)
    assert payload["tenant_id"] == "t1"
    assert payload["user_id"] == "u1"
    assert payload["role"] == "admin"


def test_access_token_expiry():
    token = create_access_token(tenant_id="t1", user_id="u1", role="user")
    settings = get_settings()
    payload = pyjwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    assert payload["exp"] > time.time()
    assert payload["type"] == "access"


def test_production_secret_guard(monkeypatch):
    """production 环境未显式配置 JARVIS_JWT_SECRET 时必须拒绝签发。"""
    monkeypatch.setenv("JARVIS_ENVIRONMENT", "production")
    monkeypatch.delenv("JARVIS_JWT_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        assert Settings(_env_file=None).environment == "production"
        assert Settings(_env_file=None).jwt_secret == "change-me-in-production-please"

        with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
            create_access_token(tenant_id="t1", user_id="u1", role="admin")

        monkeypatch.setenv("JARVIS_JWT_SECRET", "prod-secret-not-default")
        get_settings.cache_clear()
        token = create_access_token(tenant_id="t1", user_id="u1", role="admin")
        assert decode_access_token(token)["user_id"] == "u1"
    finally:
        get_settings.cache_clear()
