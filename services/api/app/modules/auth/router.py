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
    service = AuthService()
    # single-tenant stage: locate tenant by global email lookup (accepted per plan;
    # M4 moves to explicit tenant slug); async_login re-queries tenant-scoped
    user = await get_user_by_email_global(session, body.email)
    try:
        pair = await service.async_login(
            session, user.tenant_id if user else "", body.email, body.password
        )
    except HTTPException:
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
