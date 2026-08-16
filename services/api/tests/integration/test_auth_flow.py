"""认证流集成测试（真实 Postgres jarvis_test）：登录 → me → 刷新（轮换）→ 登出。

覆盖 M6-1 计划 Step 2 契约：
- 登录成功签发 access/refresh 对；
- me 返回当前用户；
- refresh 轮换：旧 refresh 立即吊销（再使用 → 401）；
- logout 吊销当前 refresh；
- 密码错误 → 401。
"""

import pytest

pytestmark = pytest.mark.integration


async def test_login_refresh_me_logout(app_client, seeded_tenant):
    # 登录
    r = await app_client.post(
        "/api/v1/auth/login", json={"email": "admin@t.com", "password": "Admin@12345"}
    )
    assert r.status_code == 200
    tokens = r.json()
    access, refresh = tokens["access_token"], tokens["refresh_token"]

    # me
    r = await app_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert r.status_code == 200
    assert r.json()["email"] == "admin@t.com"
    assert r.json()["role"] == "admin"

    # refresh（轮换：签发新 refresh 并吊销旧值）
    r = await app_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200
    new_refresh = r.json()["refresh_token"]
    assert new_refresh != refresh

    # 旧 refresh 已吊销
    r = await app_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 401

    # logout（吊销新 refresh）
    r = await app_client.post("/api/v1/auth/logout", json={"refresh_token": new_refresh})
    assert r.status_code == 200

    # 吊销闭环：logout 后回放同一 refresh → 401（M-2）
    r = await app_client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert r.status_code == 401


async def test_wrong_password_401(app_client, seeded_tenant):
    r = await app_client.post(
        "/api/v1/auth/login",
        json={"email": "admin@t.com", "password": "wrong-password"},
    )
    assert r.status_code == 401
