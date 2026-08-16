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


def test_verify_password_rejects_malformed_hash():
    assert verify_password("whatever", "not-a-bcrypt-hash") is False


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


def test_decode_rejects_non_access_token():
    settings = get_settings()
    token = pyjwt.encode(
        {"type": "refresh", "tenant_id": "t1", "user_id": "u1", "role": "user"},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(pyjwt.InvalidTokenError):
        decode_access_token(token)


def test_production_secret_guard(monkeypatch):
    """生产环境未显式配置 JARVIS_JWT_SECRET 时，签发与解码都必须拒绝（fail closed）。"""
    monkeypatch.setenv("JARVIS_ENVIRONMENT", "production")
    monkeypatch.delenv("JARVIS_JWT_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        settings = Settings(_env_file=None)
        assert settings.environment == "production"
        assert settings.jwt_secret == settings.model_fields["jwt_secret"].default

        with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
            create_access_token(tenant_id="t1", user_id="u1", role="admin")

        # 默认密钥是公开已知的：即使令牌是用它合法签发的，解码也必须在守卫处失败关闭
        forged = pyjwt.encode(
            {"type": "access", "tenant_id": "t1", "user_id": "u1", "role": "admin"},
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
        with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
            decode_access_token(forged)

        monkeypatch.setenv("JARVIS_JWT_SECRET", "prod-secret-not-default")
        get_settings.cache_clear()
        token = create_access_token(tenant_id="t1", user_id="u1", role="admin")
        assert decode_access_token(token)["user_id"] == "u1"
    finally:
        get_settings.cache_clear()


def test_production_empty_secret_guard(monkeypatch):
    """生产环境密钥为空串同样必须拒绝签发。"""
    monkeypatch.setenv("JARVIS_ENVIRONMENT", "production")
    monkeypatch.setenv("JARVIS_JWT_SECRET", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
            create_access_token(tenant_id="t1", user_id="u1", role="admin")
    finally:
        get_settings.cache_clear()


def test_production_placeholder_secret_guard(monkeypatch):
    """生产环境使用占位符密钥（please-change-me- / replace-with- 前缀，非默认值）
    同样必须拒绝签发——占位符公开已知，与默认值等效。"""
    for placeholder in (
        "please-change-me-something-else",
        "replace-with-strong-secret",
        "change-me-in-production-please-2",
    ):
        monkeypatch.setenv("JARVIS_ENVIRONMENT", "production")
        monkeypatch.setenv("JARVIS_JWT_SECRET", placeholder)
        get_settings.cache_clear()
        try:
            with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
                create_access_token(tenant_id="t1", user_id="u1", role="admin")
        finally:
            get_settings.cache_clear()


def test_production_placeholder_secret_decode_guard(monkeypatch):
    """占位符密钥签发的令牌在解码时同样必须在守卫处失败关闭。"""
    monkeypatch.setenv("JARVIS_ENVIRONMENT", "production")
    monkeypatch.setenv("JARVIS_JWT_SECRET", "please-change-me-9f3f2d")
    get_settings.cache_clear()
    try:
        settings = Settings(_env_file=None)
        forged = pyjwt.encode(
            {"type": "access", "tenant_id": "t1", "user_id": "u1", "role": "admin"},
            settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
        )
        with pytest.raises(RuntimeError, match="JARVIS_JWT_SECRET"):
            decode_access_token(forged)
    finally:
        get_settings.cache_clear()
