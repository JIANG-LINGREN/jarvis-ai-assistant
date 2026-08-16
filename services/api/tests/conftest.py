"""集成测试共享夹具（M6-1）。

安全约束（本机环境强制）：
- 集成测试只允许连接独立测试库 jarvis_test（5433）——`clean_state` 会 TRUNCATE
  全部业务表，连到 dev 库 jarvis 会清空开发数据。DB URL 非测试库时夹具直接报错拒绝运行。
- `clean_state` 仅对带 integration 标记的用例生效（标记门控），`pytest tests/unit`
  完全不触库、不受本 conftest 影响。
- 登录限流（5 次/分钟/IP+邮箱）不足以支撑整套用例的多角色登录，测试运行前把
  JARVIS_RATE_LIMIT_LOGIN 抬高为宽松值（仅测试进程内生效，不写 .env）。

观测记录（M-5，勿改架构）：曾有一次运行中 3 个用例同时在 setup 阶段抛
RuntimeError("Event loop is closed")，单独重跑与后续多轮全量均未复现，根因未定；
本 conftest 保留「每用例前 dispose DB engine + 重置 Redis 客户端」的缓解措施，
该措施与 tests/integration/test_kb.py 的既有处理方式一致。
"""

import os
import uuid
from collections.abc import Callable
from typing import Any

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

# 注意：必须在 app 模块导入前抬高登录限流上限（get_settings 首次调用后即缓存）。
# 已知限制：若 shell 已导出 JARVIS_RATE_LIMIT_LOGIN（或 .env 中已写），
# setdefault 不会覆盖该值——此时仍以导出值为准（默认 5 次/分钟，可能 429）。
os.environ.setdefault("JARVIS_RATE_LIMIT_LOGIN", "500")

from app.core.config import get_settings  # noqa: E402
from app.core.db import async_session_factory, get_engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.modules.auth.models import Tenant, User  # noqa: E402

pytest_plugins = []

# 业务表清单（对应迁移 0001-0005）。
# 注意：计划原文里的 tool_runs 表在 M5 系列并未创建（tools 模块只有
# outbox_emails / demo_sales），照抄会抛 "relation does not exist"——已按实际模型剔除。
_CLEAN_TABLES = [
    "chat_messages", "chat_sessions", "document_chunks", "documents",
    "outbox_emails", "demo_sales", "audit_logs",
    "refresh_tokens", "user_preferences", "users", "tenants",
]


def _test_db_url() -> str:
    """安全阀报错信息中展示的推荐命令。

    注意：此默认值只在错误信息里出现，并不会真正生效——若运行环境缺失
    JARVIS_DATABASE_URL，get_settings() 会回落到 .env 的 dev 库 jarvis，
    _ensure_test_db() 直接报错拒绝运行（这正是安全阀的设计意图）。
    """
    return os.environ.get(
        "JARVIS_DATABASE_URL",
        "postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis_test",
    )


async def _reset_redis() -> None:
    """每个用例前重建全局 Redis 客户端（与 DB engine 的 dispose 同理）。

    pytest-asyncio 为每个用例分配独立事件循环，而 app.core.redis 的客户端是
    模块级单例，其连接池绑定创建时的事件循环——跨用例复用会在已关闭的 loop 上
    抛 "Event loop is closed"（登录/对话限流首当其冲）。重置为 None 后
    get_redis() 会在当前 loop 重新创建。
    """
    from app.core import redis as redis_module

    client = redis_module._redis
    redis_module._redis = None
    if client is not None:
        try:
            await client.aclose()
        except Exception:  # noqa: BLE001 - 旧 loop 已关闭，无法优雅关闭其连接，直接丢弃
            pass


def _ensure_test_db() -> None:
    """安全阀：拒绝在非测试库上运行集成测试（clean_state 的 TRUNCATE 会清空数据）。"""
    url = get_settings().database_url
    if not url.rstrip("/").endswith("/jarvis_test"):
        raise RuntimeError(
            f"集成测试只允许连接独立测试库 jarvis_test，当前 database_url={url!r}。\n"
            f"正确运行命令（本机 PG 端口 5433）：\n"
            f"  cd services/api\n"
            f"  JARVIS_DATABASE_URL={_test_db_url()} "
            "../../.venv/Scripts/python -m pytest tests/integration -v --no-cov\n"
            "切勿让集成测试连到 dev 库 jarvis（clean_state 会 TRUNCATE 全部业务表）。"
        )


@pytest_asyncio.fixture
async def app_client():
    """进程内 ASGI 客户端：真实 FastAPI app + 真实 Postgres（ASGITransport）。"""
    _ensure_test_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest_asyncio.fixture(autouse=True)
async def clean_state(request):
    """每个集成用例前清空业务表（保留结构）。

    - 标记门控：仅 integration 用例生效，`pytest tests/unit` 不触库。
    - 先 dispose 全局 engine：pytest-asyncio 为每个用例分配独立事件循环，
      释放上一个 loop 的 asyncpg 残留连接，避免复用时报 "Event loop is closed"
      （与 tests/integration/test_kb.py 的既有处理方式一致）。
    """
    if request.node.get_closest_marker("integration") is None:
        return
    _ensure_test_db()
    await get_engine().dispose()
    await _reset_redis()
    async with async_session_factory()() as s:
        for table in _CLEAN_TABLES:
            await s.execute(text(f"TRUNCATE {table} CASCADE"))
        await s.commit()


@pytest_asyncio.fixture
async def seeded_tenant() -> str:
    """基础租户 TestCo：admin / analyst / user 三角色用户，返回 tenant_id。"""
    _ensure_test_db()
    async with async_session_factory()() as s:
        tid = str(uuid.uuid4())
        t = Tenant(id=tid, name="TestCo", slug=f"t-{tid[:8]}", plan="enterprise")
        s.add(t)
        await s.flush()
        for email, pw, role in [
            ("admin@t.com", "Admin@12345", "admin"),
            ("analyst@t.com", "Analyst@123456", "analyst"),
            ("user@t.com", "User@123456", "user"),
        ]:
            s.add(User(tenant_id=tid, email=email, password_hash=hash_password(pw),
                       display_name=role.title(), role=role))
        await s.commit()
        return tid


@pytest_asyncio.fixture
async def login(app_client) -> Callable:
    """登录助手（M-3 下沉共享）：返回 (client, email, password) -> access_token。"""

    async def _login(client, email: str, password: str) -> str:
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200
        return r.json()["access_token"]

    return _login


@pytest_asyncio.fixture
async def make_second_tenant(login, app_client) -> Callable:
    """第二租户助手（M-3 下沉共享）：建第二租户 + admin 并登录。

    返回 (tenant_id, Authorization headers)。
    """

    async def _make(email: str = "oa@t.com", password: str = "Other@12345") -> tuple[Any, dict]:
        async with async_session_factory()() as s:
            t2 = Tenant(name="OtherCo", slug=f"o-{uuid.uuid4().hex[:8]}", plan="enterprise")
            s.add(t2)
            await s.flush()
            s.add(User(tenant_id=t2.id, email=email, password_hash=hash_password(password),
                       display_name="OA", role="admin"))
            await s.commit()
            tid = t2.id
        tok = await login(app_client, email, password)
        return tid, {"Authorization": f"Bearer {tok}"}

    return _make
