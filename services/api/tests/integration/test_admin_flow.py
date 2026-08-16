"""管理接口集成测试（真实 Postgres jarvis_test）——承载 M5-1 reviewer 补强清单。

覆盖：
1. 分页边界：/admin/logs 的 limit/offset 由 FastAPI Query 约束（ge=0, le=500）兜底；
   /admin/users 未实现分页参数（额外 query 被忽略，按后端实际行为断言）。
2. 管理 CRUD 全路径：创建（同事务审计落点）/重复 409/非法 role 400/改名（审计）/
   跨租户 404/空 body 400。
3. 403 矩阵：analyst 与 user 对全部 5 个 admin 端点 → 403。
4. 审计落点完整性：auth.login / auth.login_failed / kb.upload / kb.delete。
5. stats 正确性：7 天窗口、tokens NULL 忽略、documents 只计 ready。
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.db import async_session_factory
from app.core.security import hash_password
from app.modules.admin.models import AuditLog
from app.modules.auth.models import Tenant, User
from app.modules.chat.models import ChatMessage, ChatSession
from app.modules.kb.models import Document

pytestmark = pytest.mark.integration


async def _login(client, email: str, password: str) -> str:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    return r.json()["access_token"]


async def _admin_headers(client) -> dict:
    tok = await _login(client, "admin@t.com", "Admin@12345")
    return {"Authorization": f"Bearer {tok}"}


async def _second_tenant_headers(client) -> dict:
    """建第二个租户 + 其 admin，返回其请求头（供跨租户用例）。"""
    async with async_session_factory()() as s:
        t2 = Tenant(name="OtherCo", slug=f"o-{uuid.uuid4().hex[:8]}", plan="enterprise")
        s.add(t2)
        await s.flush()
        s.add(User(tenant_id=t2.id, email="oa@t.com", password_hash=hash_password("Other@12345"),
                   display_name="OA", role="admin"))
        await s.commit()
    tok = await _login(client, "oa@t.com", "Other@12345")
    return {"Authorization": f"Bearer {tok}"}


async def test_admin_pagination_boundaries(app_client, seeded_tenant):
    """分页边界：/admin/logs 越界参数 → 422；limit=0 → 空列表；limit=500 放行。"""
    headers = await _admin_headers(app_client)

    for params in ({"limit": -1}, {"offset": -1}, {"limit": 501}):
        r = await app_client.get("/api/v1/admin/logs", headers=headers, params=params)
        assert r.status_code == 422, f"params={params} 应被 FastAPI Query 约束拒绝"

    # limit=0 → 空列表
    r = await app_client.get("/api/v1/admin/logs", headers=headers, params={"limit": 0})
    assert r.status_code == 200
    assert r.json() == []

    # limit=500 → 恰好放行（边界值）
    r = await app_client.get("/api/v1/admin/logs", headers=headers, params={"limit": 500})
    assert r.status_code == 200

    # /admin/users 当前无分页参数：额外 query 被 FastAPI 忽略（后端实际行为，
    # 与计划「负值 → 422」的预设不同——以真实契约为准）
    r = await app_client.get("/api/v1/admin/users", headers=headers, params={"limit": -1})
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_admin_user_crud_and_audit(app_client, seeded_tenant):
    """管理 CRUD 全路径：创建+审计落点、重复 409、非法 role 400、改名、跨租户 404、空 body 400。"""
    headers = await _admin_headers(app_client)

    # POST 创建 → 201，且同事务审计落点 admin.create_user
    r = await app_client.post("/api/v1/admin/users", headers=headers, json={
        "email": "newbie@t.com", "password": "New@12345",
        "display_name": "新用户", "role": "user",
    })
    assert r.status_code == 201
    uid = r.json()["id"]
    async with async_session_factory()() as s:
        admin = (await s.execute(select(User).where(User.email == "admin@t.com"))).scalar_one()
        row = (
            await s.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == seeded_tenant,
                    AuditLog.action == "admin.create_user",
                )
            )
        ).scalar_one()
        assert row.resource_id == uid
        assert row.detail == {"email": "newbie@t.com"}
        assert row.actor_id == admin.id  # 审计 actor 是执行操作的管理员

    # 重复邮箱 → 409
    r = await app_client.post("/api/v1/admin/users", headers=headers, json={
        "email": "newbie@t.com", "password": "New@12345",
        "display_name": "新用户", "role": "user",
    })
    assert r.status_code == 409

    # 非法 role → 400
    r = await app_client.post("/api/v1/admin/users", headers=headers, json={
        "email": "super@t.com", "password": "Super@12345",
        "display_name": "超级管理员", "role": "superadmin",
    })
    assert r.status_code == 400

    # PATCH 改名 → 200 + 审计 admin.patch_user
    r = await app_client.patch(
        f"/api/v1/admin/users/{uid}", headers=headers, json={"display_name": "改名了"}
    )
    assert r.status_code == 200
    async with async_session_factory()() as s:
        patch_row = (
            await s.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == seeded_tenant,
                    AuditLog.action == "admin.patch_user",
                )
            )
        ).scalar_one()
        assert patch_row.resource_id == uid
        assert patch_row.detail == {"display_name": "改名了"}

    # PATCH 空 body → 400（无实际变更，拒绝并避免空审计）
    r = await app_client.patch(
        f"/api/v1/admin/users/{uid}", headers=headers, json={}
    )
    assert r.status_code == 400

    # 跨租户：第二租户 admin 看不到、也改不了第一租户的用户
    other_headers = await _second_tenant_headers(app_client)
    r = await app_client.get("/api/v1/admin/users", headers=other_headers)
    assert r.status_code == 200
    assert all(u["id"] != uid for u in r.json())
    r = await app_client.patch(
        f"/api/v1/admin/users/{uid}", headers=other_headers, json={"display_name": "越权"}
    )
    assert r.status_code == 404


@pytest.mark.parametrize("email,password", [
    ("user@t.com", "User@123456"),
    ("analyst@t.com", "Analyst@123456"),
])
async def test_admin_403_matrix(app_client, seeded_tenant, email, password):
    """403 矩阵：analyst 与 user 角色对全部 5 个 admin 端点 → 403。"""
    tok = await _login(app_client, email, password)
    h = {"Authorization": f"Bearer {tok}"}

    r = await app_client.get("/api/v1/admin/users", headers=h)
    assert r.status_code == 403
    r = await app_client.post("/api/v1/admin/users", headers=h, json={
        "email": "x@t.com", "password": "X@123456", "display_name": "X",
    })
    assert r.status_code == 403
    r = await app_client.patch("/api/v1/admin/users/some-id", headers=h, json={"display_name": "X"})
    assert r.status_code == 403
    r = await app_client.get("/api/v1/admin/logs", headers=h)
    assert r.status_code == 403
    r = await app_client.get("/api/v1/admin/dashboard/stats", headers=h)
    assert r.status_code == 403


async def test_audit_trail_login_and_kb(app_client, seeded_tenant):
    """审计落点完整性：auth.login / auth.login_failed / kb.upload / kb.delete。"""
    # 登录成功 → auth.login（action 与 actor_id 正确）
    await _login(app_client, "admin@t.com", "Admin@12345")

    # 登录失败（正确用户、错误密码）→ auth.login_failed（detail 含 email）
    r = await app_client.post(
        "/api/v1/auth/login", json={"email": "admin@t.com", "password": "wrong-pw"}
    )
    assert r.status_code == 401

    async with async_session_factory()() as s:
        admin = (await s.execute(select(User).where(User.email == "admin@t.com"))).scalar_one()
        login_row = (
            await s.execute(select(AuditLog).where(AuditLog.action == "auth.login"))
        ).scalar_one()
        assert login_row.actor_id == admin.id
        assert login_row.resource_id == admin.id
        failed_row = (
            await s.execute(select(AuditLog).where(AuditLog.action == "auth.login_failed"))
        ).scalar_one()
        assert failed_row.actor_id == admin.id
        assert failed_row.detail == {"email": "admin@t.com"}

    # KB 上传与删除 → kb.upload / kb.delete 审计（kb 路由已埋点，直接断言）
    tok = await _login(app_client, "admin@t.com", "Admin@12345")
    h = {"Authorization": f"Bearer {tok}"}
    r = await app_client.post(
        "/api/v1/kb/documents", headers=h,
        files={"file": ("手册.md",
                        "# 员工手册\n\n年假制度：满一年 5 天。".encode(),
                        "text/markdown")},
    )
    assert r.status_code == 200
    doc_id = r.json()["id"]
    assert r.json()["status"] == "ready"

    r = await app_client.delete(f"/api/v1/kb/documents/{doc_id}", headers=h)
    assert r.status_code == 200

    async with async_session_factory()() as s:
        rows = (await s.execute(
            select(AuditLog.action, AuditLog.resource_id).where(
                AuditLog.tenant_id == seeded_tenant,
                AuditLog.action.in_(["kb.upload", "kb.delete"]),
            )
        )).all()
        by_action = {action: resource_id for action, resource_id in rows}
    assert by_action["kb.upload"] == doc_id
    assert by_action["kb.delete"] == doc_id


async def test_dashboard_stats_window_and_counts(app_client, seeded_tenant):
    """stats 正确性：7 天窗口（8 天前数据不计入）、tokens_used=NULL 被 sum 忽略、
    documents 只计 status=ready、users 全量计数。"""
    headers = await _admin_headers(app_client)
    tid = seeded_tenant
    now = datetime.now(UTC)

    async with async_session_factory()() as s:
        admin = (await s.execute(select(User).where(User.email == "admin@t.com"))).scalar_one()
        old_session = ChatSession(
            id=str(uuid.uuid4()), tenant_id=tid, user_id=admin.id,
            created_at=now - timedelta(days=8),
        )
        new_session = ChatSession(id=str(uuid.uuid4()), tenant_id=tid, user_id=admin.id)
        s.add_all([old_session, new_session])
        await s.flush()
        s.add_all([
            # 8 天前的消息：不得计入 7 天窗口
            ChatMessage(session_id=old_session.id, tenant_id=tid, role="user",
                        content="旧消息", created_at=now - timedelta(days=8)),
            # 窗口内：tokens_used 为 NULL 的行应被 sum 忽略但计入消息数
            ChatMessage(session_id=new_session.id, tenant_id=tid, role="user",
                        content="无 token 记录"),
            ChatMessage(session_id=new_session.id, tenant_id=tid, role="assistant",
                        content="有 token 记录", tokens_used=100),
            ChatMessage(session_id=new_session.id, tenant_id=tid, role="assistant",
                        content="另一个无 token", tokens_used=None),
        ])
        s.add(Document(tenant_id=tid, uploader_id=admin.id, filename="a.md",
                       title="a", status="ready"))
        s.add(Document(tenant_id=tid, uploader_id=admin.id, filename="b.md",
                       title="b", status="processing"))
        await s.commit()

    r = await app_client.get("/api/v1/admin/dashboard/stats", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["sessions_7d"] == 1          # 只有新会话在窗口内
    assert data["messages_7d"] == 3          # 窗口内 3 条（含 tokens NULL）
    assert data["tokens_7d"] == 100          # NULL 不参与 sum
    assert data["documents"] == 1            # 只计 status=ready
    assert data["users"] == 3                # admin / analyst / user
