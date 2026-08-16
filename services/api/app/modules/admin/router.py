from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.db import get_db_session
from app.core.deps import require_roles
from app.core.security import hash_password
from app.core.tenant import TenantContext
from app.modules.admin.models import AuditLog
from app.modules.auth.models import User

router = APIRouter(prefix="/admin", tags=["admin"])

admin_only = require_roles("admin")
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
# 管理员守卫：先经 require_roles 校验 role，再返回 TenantContext
AdminDep = Annotated[TenantContext, Depends(admin_only)]

VALID_ROLES = ("admin", "analyst", "user")


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    display_name: str
    role: str = "user"


class UserPatch(BaseModel):
    display_name: str | None = None
    role: str | None = None
    is_active: bool | None = None


@router.get("/users")
async def list_users(ctx: AdminDep, session: SessionDep) -> list[dict]:
    result = await session.execute(
        select(User).where(User.tenant_id == ctx.tenant_id).order_by(User.created_at)
    )
    return [
        {"id": u.id, "email": u.email, "display_name": u.display_name,
         "role": u.role, "is_active": u.is_active, "locale": u.locale,
         "created_at": u.created_at.isoformat()}
        for u in result.scalars().all()
    ]


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, ctx: AdminDep, session: SessionDep) -> dict:
    existing = await session.execute(
        select(User).where(User.tenant_id == ctx.tenant_id, User.email == body.email)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "user exists")
    if body.role not in VALID_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid role")
    user = User(
        tenant_id=ctx.tenant_id, email=body.email,
        password_hash=hash_password(body.password),
        display_name=body.display_name, role=body.role,
    )
    session.add(user)
    await session.flush()
    await write_audit(session, ctx, "admin.create_user", "user", user.id, {"email": body.email})
    await session.commit()
    return {"id": user.id, "email": user.email}


@router.patch("/users/{user_id}")
async def patch_user(user_id: str, body: UserPatch, ctx: AdminDep, session: SessionDep) -> dict:
    user = await session.get(User, user_id)
    if user is None or user.tenant_id != ctx.tenant_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
    updates = body.model_dump(exclude_none=True)
    # 与 create_user 的 role 白名单校验保持一致
    if "role" in updates and updates["role"] not in VALID_ROLES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid role")
    for field, value in updates.items():
        setattr(user, field, value)
    await write_audit(session, ctx, "admin.patch_user", "user", user_id, updates)
    await session.commit()
    return {"ok": True}


@router.get("/logs")
async def list_logs(ctx: AdminDep, session: SessionDep, action: str | None = None,
                    limit: int = 100, offset: int = 0) -> list[dict]:
    # 防御性上限：防止单请求拉全表
    limit = min(limit, 500)
    stmt = (
        select(AuditLog)
        .where(AuditLog.tenant_id == ctx.tenant_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if action:
        stmt = stmt.where(AuditLog.action == action)
    result = await session.execute(stmt)
    return [
        {"id": a.id, "action": a.action, "resource_type": a.resource_type,
         "resource_id": a.resource_id, "detail": a.detail, "actor_id": a.actor_id,
         "ip": a.ip, "created_at": a.created_at.isoformat()}
        for a in result.scalars().all()
    ]


@router.get("/dashboard/stats")
async def dashboard_stats(ctx: AdminDep, session: SessionDep) -> dict:
    from app.modules.chat.models import ChatMessage, ChatSession
    from app.modules.kb.models import Document

    days7 = datetime.now(UTC) - timedelta(days=7)
    sessions = (
        await session.execute(
            select(func.count()).select_from(ChatSession).where(
                ChatSession.tenant_id == ctx.tenant_id, ChatSession.created_at >= days7
            )
        )
    ).scalar() or 0
    messages = (
        await session.execute(
            select(func.count()).select_from(ChatMessage).where(
                ChatMessage.tenant_id == ctx.tenant_id, ChatMessage.created_at >= days7
            )
        )
    ).scalar() or 0
    tokens = (
        await session.execute(
            select(func.sum(ChatMessage.tokens_used)).where(
                ChatMessage.tenant_id == ctx.tenant_id, ChatMessage.created_at >= days7
            )
        )
    ).scalar() or 0
    documents = (
        await session.execute(
            select(func.count()).select_from(Document).where(
                Document.tenant_id == ctx.tenant_id, Document.status == "ready"
            )
        )
    ).scalar() or 0
    users = (
        await session.execute(
            select(func.count()).select_from(User).where(User.tenant_id == ctx.tenant_id)
        )
    ).scalar() or 0
    return {"sessions_7d": sessions, "messages_7d": messages, "tokens_7d": tokens,
            "documents": documents, "users": users}
