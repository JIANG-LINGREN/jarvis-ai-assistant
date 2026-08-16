from fastapi import HTTPException

from app.core.deps import require_roles
from app.core.tenant import TenantContext


async def test_admin_only_guard():
    ctx = TenantContext("t1", "u1", "user")
    try:
        require_roles("admin")(ctx)
        raise AssertionError("should raise")
    except HTTPException as e:
        assert e.status_code == 403


async def test_admin_ok():
    ctx = TenantContext("t1", "u1", "admin")
    assert require_roles("admin")(ctx) == ctx


async def test_analyst_denied():
    ctx = TenantContext("t1", "u1", "analyst")
    try:
        require_roles("admin")(ctx)
        raise AssertionError("should raise")
    except HTTPException as e:
        assert e.status_code == 403
