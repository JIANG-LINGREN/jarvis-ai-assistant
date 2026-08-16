import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.db import get_db_session
from app.core.deps import get_tenant_context, require_roles
from app.core.tenant import TenantContext
from app.main import app


class _EmptyRows:
    def scalars(self):
        return self

    def all(self):
        return []


class _StubSession:
    """list_logs 只需 execute；查询参数校验在依赖解析后即生效。"""

    async def execute(self, stmt):
        return _EmptyRows()


@pytest.fixture
def admin_client():
    app.dependency_overrides[get_db_session] = lambda: _StubSession()
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext("t1", "u1", "admin")
    yield TestClient(app)
    app.dependency_overrides.clear()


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


# I-1: 负值/超上限分页参数必须由 Query 校验拦为 422，绝不落到 SQL（PG 对负 LIMIT 报错）
def test_list_logs_rejects_negative_limit(admin_client):
    assert admin_client.get("/api/v1/admin/logs?limit=-1").status_code == 422


def test_list_logs_rejects_negative_offset(admin_client):
    assert admin_client.get("/api/v1/admin/logs?offset=-1").status_code == 422


def test_list_logs_rejects_oversize_limit(admin_client):
    assert admin_client.get("/api/v1/admin/logs?limit=501").status_code == 422


def test_list_logs_zero_limit_ok(admin_client):
    resp = admin_client.get("/api/v1/admin/logs?limit=0")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_logs_default_limit_ok(admin_client):
    assert admin_client.get("/api/v1/admin/logs").status_code == 200
