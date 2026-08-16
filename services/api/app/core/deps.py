from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db_session
from app.core.tenant import TenantContext

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


async def get_tenant_context(request: Request, session: SessionDep) -> TenantContext:
    ctx: TenantContext | None = getattr(request.state, "tenant", None)
    if ctx is None:
        from app.modules.auth.router import get_current_user

        ctx = await get_current_user(request, session)
    return ctx


TenantDep = Annotated[TenantContext, Depends(get_tenant_context)]


def require_roles(*roles: str) -> Callable:
    def checker(ctx: TenantDep) -> TenantContext:
        if ctx.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role")
        return ctx

    return checker
