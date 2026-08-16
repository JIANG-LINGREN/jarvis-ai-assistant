from fastapi import HTTPException

from app.core.tenant import TenantContext


def test_require_roles_ok():
    from app.core.deps import require_roles

    ctx = TenantContext(tenant_id="t1", user_id="u1", role="admin")
    assert require_roles("admin")(ctx) == ctx
    assert require_roles("admin", "analyst")(ctx) == ctx


def test_require_roles_forbidden():
    from app.core.deps import require_roles

    ctx = TenantContext(tenant_id="t1", user_id="u1", role="user")
    try:
        require_roles("admin")(ctx)
        raise AssertionError("should raise")
    except HTTPException as e:
        assert e.status_code == 403
