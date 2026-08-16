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
from app.modules.tools.models import DemoSale
from app.modules.tools.registry import TOOLS
from app.modules.tools.tools import calculator, demo_sales_query, get_time, send_email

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


@pytest.mark.parametrize("expression, message", [
    ("", "expression required"),
    ("   ", "expression required"),
    ("x" * 101, "expression too long"),
    ("abc", "invalid expression"),
    ("__import__('os').system('ls')", "invalid expression"),
])
async def test_calculator_rejects_bad_expression(expression, message):
    """M6-2：非法表达式必须带可区分的错误消息（前端/agent 靠消息定级）。"""
    with pytest.raises(ValueError, match=message):
        await calculator(None, CTX, {"expression": expression})  # type: ignore[arg-type]


async def test_calculator_eval_failure_message():
    """语法合法但求值失败（除零）→ evaluation failed 消息（区别于白名单拒绝）。"""
    with pytest.raises(ValueError, match="evaluation failed"):
        await calculator(None, CTX, {"expression": "1/0"})  # type: ignore[arg-type]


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


# ---------- demo_sales_query ----------


class _ScalarsResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _SalesSession:
    """demo_sales_query 用内存会话：解析 stmt 的 where 条件并过滤预设行（等价于真实 SQL）。"""

    def __init__(self, rows):
        self.rows = rows
        self.last_stmt = None

    async def execute(self, stmt):
        from sqlalchemy.sql.expression import BinaryExpression, BooleanClauseList

        self.last_stmt = stmt
        where: dict[str, object] = {}

        def walk(expr):
            if isinstance(expr, BooleanClauseList):
                for clause in expr.clauses:
                    walk(clause)
            elif isinstance(expr, BinaryExpression):
                name = getattr(expr.left, "name", None)
                if name:
                    where[name] = getattr(expr.right, "value", expr.right)

        if stmt.whereclause is not None:
            walk(stmt.whereclause)
        rows = self.rows
        if "month" in where:
            rows = [r for r in rows if r.month == where["month"]]
        if "product" in where:
            rows = [r for r in rows if r.product == where["product"]]
        if "region" in where:
            rows = [r for r in rows if r.region == where["region"]]
        return _ScalarsResult(rows)


def _sale(month, product, region, units, revenue) -> DemoSale:
    return DemoSale(
        tenant_id="t1", month=month, product=product, region=region,
        units=units, revenue=revenue,
    )


async def test_demo_sales_month_out_of_range():
    for month in (0, 7, 13, -1):
        with pytest.raises(ValueError, match="month must be 1-6"):
            await demo_sales_query(None, CTX, {"month": month})  # type: ignore[arg-type]


async def test_demo_sales_invalid_month_type():
    with pytest.raises(ValueError, match="invalid month"):
        await demo_sales_query(None, CTX, {"month": "abc"})  # type: ignore[arg-type]


async def test_demo_sales_filters_and_aggregates():
    rows = [
        _sale(1, "产品A", "华东", 10, 1000),
        _sale(2, "产品A", "华南", 20, 2000),
        _sale(3, "产品B", "华东", 5, 500),
    ]
    session = _SalesSession(rows)
    filters = {"month": 1, "product": "产品A", "region": "华东"}
    result = await demo_sales_query(session, CTX, filters)

    assert result["rows"] == [
        {"month": 1, "product": "产品A", "region": "华东", "units": 10, "revenue": 1000},
    ]
    assert result["summary"] == {"total_revenue": 1000, "total_units": 10, "count": 1}
    assert result["truncated"] is False
    # 过滤条件确实落到 SQL（fake 记录的 stmt 含 where 条件）
    assert "month" in str(session.last_stmt)
    assert "region" in str(session.last_stmt)


async def test_demo_sales_no_filter_returns_all():
    rows = [_sale(1, "A", "华东", 1, 10), _sale(2, "B", "华南", 2, 20)]
    session = _SalesSession(rows)
    result = await demo_sales_query(session, CTX, {})
    assert result["summary"] == {"total_revenue": 30, "total_units": 3, "count": 2}
    assert result["truncated"] is False


async def test_demo_sales_truncates_rows_but_full_summary():
    rows = [_sale(i % 6 + 1, "P", "华东", i, i * 100) for i in range(1, 60)]
    session = _SalesSession(rows)
    result = await demo_sales_query(session, CTX, {})
    assert result["truncated"] is True
    assert len(result["rows"]) == 50
    # summary 基于全量 59 行，不受预览截断影响
    assert result["summary"]["count"] == 59
    assert result["summary"]["total_units"] == sum(i for i in range(1, 60))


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
