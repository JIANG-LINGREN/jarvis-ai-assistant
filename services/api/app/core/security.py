import time
from typing import Any

import bcrypt
import jwt as pyjwt

from app.core.config import Settings, get_settings


_PLACEHOLDER_PREFIXES = ("change-me-", "please-change-me-", "replace-with-")


def _guard_production_secret(settings: Settings) -> None:
    """生产环境必须显式配置 JWT 密钥，否则签发与解码一律拒绝（fail closed）。

    默认密钥与占位符都是公开已知的，任何仍在使用它们的请求都必须被拦截。
    """
    if settings.environment == "production":
        secret = settings.jwt_secret
        if (
            not secret
            or secret == settings.model_fields["jwt_secret"].default
            or secret.startswith(_PLACEHOLDER_PREFIXES)
        ):
            raise RuntimeError("production environment requires explicit JARVIS_JWT_SECRET")


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def _encode(payload: dict[str, Any], ttl_seconds: int) -> str:
    settings = get_settings()
    _guard_production_secret(settings)
    now = int(time.time())
    return pyjwt.encode(
        {**payload, "iat": now, "exp": now + ttl_seconds},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def create_access_token(tenant_id: str, user_id: str, role: str) -> str:
    return _encode(
        {"type": "access", "tenant_id": tenant_id, "user_id": user_id, "role": role},
        get_settings().access_token_minutes * 60,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    _guard_production_secret(settings)
    payload = pyjwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    if payload.get("type") != "access":
        raise pyjwt.InvalidTokenError("not an access token")
    return payload
