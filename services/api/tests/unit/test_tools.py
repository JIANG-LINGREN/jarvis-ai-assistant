"""工具注册表与 4 个内置工具测试。

- handler 单测直接调用（get_time/calculator/send_email），send_email 用内存 FakeSession
  （沿用 test_chat_service.py 的 FakeSession 模式）验证入库对象与 commit。
- 路由 404/400/200/鉴权经 ASGI TestClient + dependency_overrides（沿用
  test_auth_router.py / test_kb_router.py 惯例），不触真实 DB。
"""

import pytest
from fastapi.testclient import TestClient

from app.core.db import get_db_session
from app.core.deps import get_tenant_context
from app.core.tenant import TenantContext
from app.main import app
from app.modules.tools.registry import TOOLS
from app.modules.tools.tools import calculator, get_time, send_email

CTX = TenantContext("t1", "u1", "admin")


class FakeSession:
    """send_email 用内存会话：add 记录对象，flush/commit no-op 并计数。"""

    def __init__(self):
        self.added: list = []
        self.commits = 0

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


# ---------- handler 单测 ----------


async def test_get_time():
    result = await get_time(None, CTX, {})  # type: ignore[arg-type]
    assert "datetime" in result


async def test_calculator_ok():
    assert (await calculator(None, CTX, {"expression": "1+2*3"}))["result"] == 7  # type: ignore[arg-type]


async def test_calculator_rejects_injection():
    with pytest.raises(ValueError):
        await calculator(None, CTX, {"expression": "__import__('os').system('ls')"})  # type: ignore[arg-type]


@pytest.mark.parametrize("expression", ["", "   ", "x" * 101])
async def test_calculator_rejects_bad_expression(expression):
    with pytest.raises(ValueError):
        await calculator(None, CTX, {"expression": expression})  # type: ignore[arg-type]


async def test_calculator_float_noise_documented():
    """0.1+0.2 的浮点噪声是已知行为（不做 round），断言用 approx 记录。"""
    result = await calculator(None, CTX, {"expression": "0.1+0.2"})  # type: ignore[arg-type]
    assert result["result"] == pytest.approx(0.3)


async def test_registry_has_four_tools():
    assert set(TOOLS) == {"get_time", "calculator", "send_email", "demo_sales_query"}


# ---------- send_email ----------


async def test_send_email_invalid_address():
    session = FakeSession()
    with pytest.raises(ValueError):
        await send_email(session, CTX, {"to_email": "not-an-email", "subject": "s"})
    assert session.added == []


async def test_send_email_queues_and_commits():
    session = FakeSession()
    args = {"to_email": "a@b.com", "subject": "Hello", "body": "body"}
    result = await send_email(session, CTX, args)
    assert result == {"status": "queued", "to_email": "a@b.com", "subject": "Hello"}
    assert session.commits == 1  # 落库依赖 commit，缺了会静默丢邮件
    assert len(session.added) == 1
    msg = session.added[0]
    assert msg.tenant_id == "t1"
    assert msg.to_email == "a@b.com"
    assert msg.subject == "Hello"
    assert msg.body == "body"
    assert msg.status == "queued"


async def test_send_email_subject_too_long():
    session = FakeSession()
    with pytest.raises(ValueError):
        await send_email(session, CTX, {"to_email": "a@b.com", "subject": "s" * 300})
    assert session.commits == 0
    assert session.added == []


async def test_send_email_email_too_long():
    session = FakeSession()
    with pytest.raises(ValueError):
        await send_email(session, CTX, {"to_email": f"a@{'b' * 300}.com", "subject": "s"})
    assert session.commits == 0


async def test_send_email_rejects_non_str_args():
    session = FakeSession()
    with pytest.raises(ValueError):
        await send_email(session, CTX, {"to_email": ["a@b.com", "c@d.com"], "subject": "s"})
    with pytest.raises(ValueError):
        await send_email(session, CTX, {"to_email": "a@b.com", "subject": 42})
    assert session.commits == 0
    assert session.added == []


async def test_send_email_json_null_not_literal_none():
    """JSON null 应落空字符串而非字面 "None"。"""
    session = FakeSession()
    result = await send_email(session, CTX, {"to_email": "a@b.com", "subject": None, "body": None})
    assert result["subject"] == ""
    msg = session.added[0]
    assert msg.subject == ""
    assert msg.body == ""


# ---------- 路由 ----------


@pytest.fixture
def client():
    app.dependency_overrides[get_db_session] = lambda: FakeSession()
    app.dependency_overrides[get_tenant_context] = lambda: CTX
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def client_no_auth():
    """只覆盖 session，不覆盖租户依赖：验证端点强制鉴权。"""
    app.dependency_overrides[get_db_session] = lambda: FakeSession()
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_list_tools_returns_schemas(client):
    resp = client.get("/api/v1/tools")
    assert resp.status_code == 200
    schemas = resp.json()
    assert {s["function"]["name"] for s in schemas} == {
        "get_time", "calculator", "send_email", "demo_sales_query",
    }


def test_list_tools_requires_auth(client_no_auth):
    assert client_no_auth.get("/api/v1/tools").status_code == 401


def test_run_unknown_tool_returns_404(client):
    resp = client.post("/api/v1/tools/nope/run", json={})
    assert resp.status_code == 404


def test_run_calculator_invalid_returns_400(client):
    resp = client.post(
        "/api/v1/tools/calculator/run", json={"expression": "__import__('os').system('ls')"},
    )
    assert resp.status_code == 400


def test_run_calculator_ok(client):
    resp = client.post("/api/v1/tools/calculator/run", json={"expression": "1+2*3"})
    assert resp.status_code == 200
    assert resp.json() == {"name": "calculator", "result": {"result": 7}}
