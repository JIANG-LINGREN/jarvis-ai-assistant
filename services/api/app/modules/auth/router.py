from typing import Annotated

import jwt as pyjwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.db import get_db_session
from app.core.logging import get_logger
from app.core.security import decode_access_token
from app.core.tenant import TenantContext
from app.modules.auth.repository import get_user_by_email_global, get_user_by_id
from app.modules.auth.schemas import LoginRequest, RefreshRequest, TokenPair, UserOut
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger(__name__)

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


async def get_current_user(request: Request, session: SessionDep) -> TenantContext:
    """Validate bearer JWT, inject request.state.tenant for get_tenant_context reuse."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    try:
        payload = decode_access_token(auth[7:])
    except pyjwt.ExpiredSignatureError:
        log.warning("auth.token_rejected", reason="expired", ip=_client_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token expired") from None
    except pyjwt.InvalidTokenError:
        log.warning("auth.token_rejected", reason="invalid", ip=_client_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token") from None
    user_id = payload.get("user_id")
    if user_id is None:
        log.warning("auth.token_rejected", reason="missing user_id", ip=_client_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")
    user = await get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        log.warning("auth.user_rejected", reason="inactive or missing", ip=_client_ip(request))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user inactive or missing")
    ctx = TenantContext(tenant_id=user.tenant_id, user_id=user.id, role=user.role)
    request.state.tenant = ctx
    return ctx


CurrentUserDep = Annotated[TenantContext, Depends(get_current_user)]


@router.post("/login", response_model=TokenPair)
async def login(body: LoginRequest, request: Request, session: SessionDep) -> TokenPair:
    # M5-5：登录限流（Redis 固定窗口，按客户端 IP + 邮箱——IP 级桶防全站共享坍缩，
    # email 维度缓解 NAT 误伤并纵深防单账号爆破）；Redis 不可用时 allow 抛错 → 500，
    # 限流器挂了不放行（拒绝服务优于放开）。
    from app.core.limiter import get_login_limiter
    from app.core.redis import get_redis

    limiter = get_login_limiter(get_redis())
    client_ip = _client_ip(request) or "unknown"
    if not await limiter.allow(f"{client_ip}:{body.email}:login"):
        log.warning("auth.rate_limited", ip=client_ip, email=body.email)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "请求过于频繁，请稍后再试",
            headers={"Retry-After": str(limiter.window_seconds)},
        )
    service = AuthService()
    # single-tenant stage: locate tenant by global email lookup (accepted per plan;
    # M4 moves to explicit tenant slug); async_login re-queries tenant-scoped
    user = await get_user_by_email_global(session, body.email)
    try:
        pair = await service.async_login(
            session, user.tenant_id if user else "", body.email, body.password
        )
    except HTTPException:
        # M5-2：user 存在（密码错误/已禁用）时落审计；user 不存在（未知邮箱）受
        # AuditLog FK 约束无法写，保留 log.warning 即可。审计先 commit 落库再 raise，
        # 避免 FastAPI 依赖关闭时回滚（失败路径原本无 commit）。
        if user is not None:
            await write_audit(
                session, TenantContext(user.tenant_id, user.id, user.role),
                "auth.login_failed", "session", user.id,
                detail={"email": body.email}, ip=_client_ip(request),
            )
        await session.commit()
        log.warning(
            "auth.login_failed",
            email=body.email,
            tenant_id=user.tenant_id if user else None,
            ip=_client_ip(request),
        )
        raise
    await write_audit(
        session, TenantContext(user.tenant_id, user.id, user.role), "auth.login",
        "session", user.id, ip=_client_ip(request),
    )
    await session.commit()
    return pair


@router.post("/refresh", response_model=TokenPair)
async def refresh(body: RefreshRequest, session: SessionDep) -> TokenPair:
    try:
        pair = await AuthService().refresh(session, body.refresh_token)
    except HTTPException as exc:
        log.warning("auth.refresh_rejected", reason=exc.detail)
        raise
    # M5-2：成功刷新写 auth.refresh 审计。decode 防御性包 try——refresh 是外部可控
    # 入口，垃圾 access_token 不应击穿成 500；内部签发 token 正常不会失败。
    try:
        payload = decode_access_token(pair.access_token)
    except (pyjwt.ExpiredSignatureError, pyjwt.InvalidTokenError):
        payload = None
    if payload and payload.get("user_id"):
        user = await get_user_by_id(session, payload["user_id"])
        if user:
            await write_audit(
                session, TenantContext(user.tenant_id, user.id, user.role),
                "auth.refresh", "session", user.id,
            )
    await session.commit()
    return pair


@router.post("/logout")
async def logout(body: RefreshRequest, session: SessionDep) -> dict:
    await AuthService().logout(session, body.refresh_token)
    await session.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(ctx: CurrentUserDep, session: SessionDep) -> UserOut:
    user = await get_user_by_id(session, ctx.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "user missing")
    return UserOut(
        id=user.id, email=user.email, display_name=user.display_name,
        role=user.role, locale=user.locale, tenant_id=user.tenant_id,
    )
