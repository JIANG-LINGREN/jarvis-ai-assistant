from datetime import UTC, datetime

import pytest
from fakes import make_user
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.db import get_db_session
from app.core.deps import get_tenant_context, require_roles
from app.core.tenant import TenantContext
from app.main import app
from app.modules.admin.models import AuditLog
from app.modules.auth.models import User


def _where_value(stmt, column: str):
    """从 whereclause 提取指定列的绑定值；无该条件返回 None（等价真实 SQL 语义）。"""
    from sqlalchemy.sql.expression import BinaryExpression, BooleanClauseList

    found = []

    def walk(expr):
        if isinstance(expr, BooleanClauseList):
            for clause in expr.clauses:
                walk(clause)
        elif isinstance(expr, BinaryExpression):
            if getattr(expr.left, "name", None) == column:
                found.append(getattr(expr.right, "value", expr.right))

    if stmt.whereclause is not None:
        walk(stmt.whereclause)
    return found[0] if found else None


class _EmptyRows:
    def scalars(self):
        return self

    def all(self):
        return []


class _StubSession:
    """list_logs 只需 execute；查询参数校验在依赖解析后即生效。"""

    async def execute(self, stmt):
        return _EmptyRows()


class _RowResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._rows[0] if self._rows else 0


class AdminFakeSession:
    """Admin 路由内存会话：按表名路由 execute/get，add/flush/commit/rollback 计数。"""

    def __init__(self, users=None, logs=None, counts=None):
        self.users = list(users or [])
        self.logs = list(logs or [])
        self.counts = counts or {}
        self.added: list = []
        self.commits = 0
        self.rollbacks = 0
        self._seq = 0
        self.last_stmt = None

    async def execute(self, stmt):
        self.last_stmt = stmt
        text = str(stmt)
        if "audit_logs" in text:
            # 模拟 SQL：只有路由把 action 条件追加进 whereclause 时才会过滤
            action = _where_value(stmt, "action")
            if action is not None:
                return _RowResult([r for r in self.logs if r.action == action])
            return _RowResult(self.logs)
        if "chat_messages" in text:
            if "sum" in text:
                return _RowResult([self.counts.get("tokens", 0)])
            return _RowResult([self.counts.get("messages", 0)])
        if "chat_sessions" in text:
            return _RowResult([self.counts.get("sessions", 0)])
        if "documents" in text:
            return _RowResult([self.counts.get("documents", 0)])
        if "users" in text:
            # 列表查询返回行；dashboard 的 count 聚合返回数字
            if "count" in text:
                return _RowResult([self.counts.get("users", 0)])
            return _RowResult(self.users)
        return _RowResult([])

    async def get(self, model, pk):
        if getattr(model, "__tablename__", None) == "users":
            return next((u for u in self.users if u.id == pk), None)
        return None

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        for obj in self.added:
            if isinstance(obj, User) and obj.id is None:
                self._seq += 1
                obj.id = f"new-user-{self._seq}"
            if isinstance(obj, AuditLog) and obj.id is None:
                self._seq += 1
                obj.id = f"audit-{self._seq}"

    async def rollback(self):
        self.rollbacks += 1

    async def commit(self):
        self.commits += 1


class _FlushErrorSession(AdminFakeSession):
    """flush 抛唯一约束冲突（create_user 竞态路径）。"""

    async def flush(self):
        raise IntegrityError("INSERT INTO users", {}, Exception("duplicate key"))


@pytest.fixture
def admin_client():
    app.dependency_overrides[get_db_session] = lambda: _StubSession()
    app.dependency_overrides[get_tenant_context] = lambda: TenantContext("t1", "u1", "admin")
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def make_admin_client():
    def _make(session: AdminFakeSession) -> TestClient:
        app.dependency_overrides[get_db_session] = lambda: session
        app.dependency_overrides[get_tenant_context] = lambda: TenantContext("t1", "u1", "admin")
        return TestClient(app)

    yield _make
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


def test_list_logs_filters_by_action(make_admin_client):
    """action 过滤必须真实落到 SQL where 并过滤结果。

    回归锁：若路由删除 `if action: stmt = stmt.where(...)`，whereclause 不再含
    action 条件，stub 便不会过滤 → 两条日志都会返回 → 本测试必然失败。
    """
    created = datetime.now(UTC)
    rows = [
        AuditLog(id="a1", tenant_id="t1", actor_id="u1", action="kb.upload",
                 resource_type="document", resource_id="d1",
                 detail={"filename": "手册.md"}, created_at=created),
        AuditLog(id="a2", tenant_id="t1", actor_id="u1", action="admin.patch_user",
                 resource_type="user", resource_id="u2", created_at=created),
    ]
    session = AdminFakeSession(logs=rows)
    client = make_admin_client(session)
    resp = client.get("/api/v1/admin/logs?action=kb.upload")
    assert resp.status_code == 200
    body = resp.json()
    assert [a["id"] for a in body] == ["a1"]
    # 条件确实出现在 whereclause（stub 的过滤依赖它，双保险断言）
    assert _where_value(session.last_stmt, "action") == "kb.upload"
    # 未传 action 时不追加条件，全部返回
    all_resp = client.get("/api/v1/admin/logs")
    assert [a["id"] for a in all_resp.json()] == ["a1", "a2"]


# ---------- users ----------

def test_list_users_returns_owned_users(make_admin_client):
    u = make_user(id="u9", email="li@acme.com", display_name="李工", role="analyst",
                  created_at=datetime.now(UTC))
    client = make_admin_client(AdminFakeSession(users=[u]))
    resp = client.get("/api/v1/admin/users")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0] == {
        "id": "u9", "email": "li@acme.com", "display_name": "李工",
        "role": "analyst", "is_active": True, "locale": "zh-CN",
        "created_at": u.created_at.isoformat(),
    }


def test_create_user_conflict_when_email_exists(make_admin_client):
    """I-1：显式预检命中已有邮箱 → 409，且不得执行任何写入。"""
    existing = make_user(email="admin@acme.com")
    session = AdminFakeSession(users=[existing])
    client = make_admin_client(session)
    resp = client.post(
        "/api/v1/admin/users",
        json={"email": "admin@acme.com", "password": "pw123456",
              "display_name": "重复用户", "role": "user"},
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "user exists"
    assert session.added == []
    assert session.commits == 0


def test_create_user_rejects_invalid_role(make_admin_client):
    session = AdminFakeSession()
    client = make_admin_client(session)
    resp = client.post(
        "/api/v1/admin/users",
        json={"email": "x@acme.com", "password": "pw123456",
              "display_name": "X", "role": "owner"},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid role"
    assert session.added == []


def test_create_user_success_writes_audit(make_admin_client):
    session = AdminFakeSession()
    client = make_admin_client(session)
    resp = client.post(
        "/api/v1/admin/users",
        json={"email": "new@acme.com", "password": "pw123456",
              "display_name": "新人", "role": "analyst"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["id"] == "new-user-1"  # FakeSession.flush 派发的 id
    assert body["email"] == "new@acme.com"
    # 审计：create_user 在 commit 前写 admin.create_user
    assert len(session.added) == 2
    audit = next(a for a in session.added if isinstance(a, AuditLog))
    assert audit.action == "admin.create_user"
    assert audit.actor_id == "u1"
    assert audit.resource_id == "new-user-1"
    assert audit.detail == {"email": "new@acme.com"}
    assert session.commits == 1


def test_create_user_integrity_error_maps_to_409_with_rollback(make_admin_client):
    """M-3：check-then-insert 竞态（flush 抛唯一约束）→ 409 且回滚。"""
    session = _FlushErrorSession()
    client = make_admin_client(session)
    resp = client.post(
        "/api/v1/admin/users",
        json={"email": "race@acme.com", "password": "pw123456",
              "display_name": "竞态", "role": "user"},
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "user exists"
    assert session.rollbacks == 1
    assert session.commits == 0


def test_create_user_missing_fields_422(make_admin_client):
    client = make_admin_client(AdminFakeSession())
    resp = client.post("/api/v1/admin/users", json={"email": "bad@acme.com"})
    assert resp.status_code == 422


def test_patch_user_404_when_missing(make_admin_client):
    session = AdminFakeSession()
    client = make_admin_client(session)
    resp = client.patch("/api/v1/admin/users/ghost", json={"display_name": "X"})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "user not found"
    assert session.commits == 0


def test_patch_user_404_when_cross_tenant(make_admin_client):
    """I-1：跨租户用户不可见——即便 id 存在，也按 404 处理（不泄漏存在性）。"""
    other = make_user(id="u99", tenant_id="t-other", email="other@acme.com")
    session = AdminFakeSession(users=[other])
    client = make_admin_client(session)
    resp = client.patch("/api/v1/admin/users/u99", json={"display_name": "X"})
    assert resp.status_code == 404
    assert session.commits == 0


def test_patch_user_empty_body_rejected(make_admin_client):
    """M-2：PATCH {} / 全 null 无实际变更 → 400，拒绝空审计。"""
    u = make_user(id="u1", email="admin@acme.com")
    session = AdminFakeSession(users=[u])
    client = make_admin_client(session)
    resp = client.patch("/api/v1/admin/users/u1", json={})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "no fields to update"
    assert session.added == []
    resp2 = client.patch("/api/v1/admin/users/u1", json={"display_name": None})
    assert resp2.status_code == 400


def test_patch_user_invalid_role_rejected(make_admin_client):
    u = make_user(id="u1", email="admin@acme.com")
    session = AdminFakeSession(users=[u])
    client = make_admin_client(session)
    resp = client.patch("/api/v1/admin/users/u1", json={"role": "owner"})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid role"


def test_patch_user_success_updates_and_audits(make_admin_client):
    u = make_user(id="u1", email="admin@acme.com", role="admin")
    session = AdminFakeSession(users=[u])
    client = make_admin_client(session)
    resp = client.patch(
        "/api/v1/admin/users/u1",
        json={"display_name": "新名字", "role": "analyst", "is_active": False},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert u.display_name == "新名字"
    assert u.role == "analyst"
    assert u.is_active is False
    audit = next(a for a in session.added if isinstance(a, AuditLog))
    assert audit.action == "admin.patch_user"
    assert audit.detail == {"display_name": "新名字", "role": "analyst", "is_active": False}
    assert session.commits == 1


# ---------- dashboard ----------

def test_dashboard_stats_counts_each_metric(make_admin_client):
    """每个指标独立计数查询：7 天会话/消息/token、ready 文档、租户用户数。"""
    session = AdminFakeSession(counts={
        "sessions": 3, "messages": 21, "tokens": 1500, "documents": 4, "users": 2,
    })
    client = make_admin_client(session)
    resp = client.get("/api/v1/admin/dashboard/stats")
    assert resp.status_code == 200
    assert resp.json() == {
        "sessions_7d": 3, "messages_7d": 21, "tokens_7d": 1500,
        "documents": 4, "users": 2,
    }


def test_dashboard_stats_zero_when_no_rows(make_admin_client):
    """无数据时各计数必须回退为 0（不抛 None）。"""
    client = make_admin_client(AdminFakeSession())
    resp = client.get("/api/v1/admin/dashboard/stats")
    assert resp.status_code == 200
    assert resp.json() == {
        "sessions_7d": 0, "messages_7d": 0, "tokens_7d": 0,
        "documents": 0, "users": 0,
    }
