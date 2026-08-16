from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.tenant import TenantContext


def get_tenant_context(request: Request) -> TenantContext:
    ctx: TenantContext | None = getattr(request.state, "tenant", None)
    if ctx is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing tenant context")
    return ctx


TenantDep = Annotated[TenantContext, Depends(get_tenant_context)]


def require_roles(*roles: str) -> Callable:
    def checker(ctx: TenantDep) -> TenantContext:
        if ctx.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient role")
        return ctx

    return checker
