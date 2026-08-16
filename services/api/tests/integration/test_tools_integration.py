"""Tools 集成测试（真实 Postgres）：send_email 落库 + demo_sales_query 查库。

必须连接独立测试库 jarvis_test 运行（M6-1 起 conftest 安全阀拒绝非测试库，
TRUNCATE 会清空业务表，绝不允许连 dev 库 jarvis）：
  cd services/api
  JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis_test \
    ../../.venv/Scripts/python -m pytest tests/integration -v --no-cov
outbox_emails/demo_sales 对 tenants 有真实外键，fixture 以固定 id 建测试租户/用户
（含一个"其他租户"供隔离用例）并在清理时按外键顺序删除（outbox → demo_sales →
users → tenants）。
"""

import pytest
from sqlalchemy import delete, select

from app.core.db import async_session_factory, get_engine
from app.core.tenant import TenantContext
from app.modules.auth.models import Tenant, User
from app.modules.tools.models import DemoSale, OutboxEmail
from app.modules.tools.tools import demo_sales_query, send_email

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
]

CTX = TenantContext(tenant_id="t-tools", user_id="u-tools", role="admin")
OTHER_TENANT = "t-tools-other"


@pytest.fixture(autouse=True)
async def clean_db():
    # 每个用例独占事件循环：释放全局 engine 的 asyncpg 连接池，
    # 避免上一个 loop 的残留连接在当前 loop 上复用时抛 "Event loop is closed"。
    await get_engine().dispose()
    async with async_session_factory()() as s:
        await s.execute(
            delete(OutboxEmail).where(OutboxEmail.tenant_id.in_([CTX.tenant_id, OTHER_TENANT]))
        )
        await s.execute(
            delete(DemoSale).where(DemoSale.tenant_id.in_([CTX.tenant_id, OTHER_TENANT]))
        )
        await s.execute(delete(User).where(User.id == CTX.user_id))
        await s.execute(delete(Tenant).where(Tenant.id.in_([CTX.tenant_id, OTHER_TENANT])))
        s.add(Tenant(id=CTX.tenant_id, name="工具集成测试租户", slug="t-tools", plan="enterprise"))
        s.add(Tenant(id=OTHER_TENANT, name="其他租户", slug="t-tools-other", plan="enterprise"))
        await s.flush()
        s.add(User(
            id=CTX.user_id, tenant_id=CTX.tenant_id, email="u-tools@test.local",
            password_hash="unused", display_name="工具集成测试用户", role="admin",
        ))
        await s.commit()
    yield
    async with async_session_factory()() as s:
        await s.execute(
            delete(OutboxEmail).where(OutboxEmail.tenant_id.in_([CTX.tenant_id, OTHER_TENANT]))
        )
        await s.execute(
            delete(DemoSale).where(DemoSale.tenant_id.in_([CTX.tenant_id, OTHER_TENANT]))
        )
        await s.execute(delete(User).where(User.id == CTX.user_id))
        await s.execute(delete(Tenant).where(Tenant.id.in_([CTX.tenant_id, OTHER_TENANT])))
        await s.commit()
    await get_engine().dispose()


async def test_send_email_persists_row():
    """I1 真实 DB 回归保护：send_email 必须 commit，否则行静默丢失（FakeSession 抓不到）。"""
    async with async_session_factory()() as s:
        result = await send_email(
            s, CTX, {"to_email": "boss@acme.com", "subject": "季度汇报", "body": "见附件"},
        )
        assert result == {"status": "queued", "to_email": "boss@acme.com", "subject": "季度汇报"}
        rows = (await s.execute(
            select(OutboxEmail).where(OutboxEmail.tenant_id == CTX.tenant_id)
        )).scalars().all()
        assert len(rows) == 1
        msg = rows[0]
        assert msg.to_email == "boss@acme.com"
        assert msg.subject == "季度汇报"
        assert msg.body == "见附件"
        assert msg.status == "queued"
        assert msg.created_at is not None


async def test_demo_sales_query_filters_and_aggregates():
    async with async_session_factory()() as s:
        s.add_all([
            DemoSale(
                tenant_id=CTX.tenant_id, month=1, product="智能音箱", region="华东",
                units=100, revenue=100000,
            ),
            DemoSale(
                tenant_id=CTX.tenant_id, month=2, product="智能手环", region="华南",
                units=200, revenue=50000,
            ),
            DemoSale(
                tenant_id=CTX.tenant_id, month=3, product="智能音箱", region="华北",
                units=50, revenue=60000,
            ),
        ])
        await s.commit()

        # 全查聚合
        result = await demo_sales_query(s, CTX, {})
        assert result["summary"]["count"] == 3
        assert result["summary"]["total_revenue"] == 210000
        assert result["summary"]["total_units"] == 350
        assert len(result["rows"]) == 3

        # month 过滤
        result = await demo_sales_query(s, CTX, {"month": 2})
        assert result["summary"]["count"] == 1
        assert result["rows"][0]["product"] == "智能手环"
        assert result["rows"][0]["month"] == 2

        # product 过滤
        result = await demo_sales_query(s, CTX, {"product": "智能音箱"})
        assert result["summary"]["count"] == 2
        assert all(r["product"] == "智能音箱" for r in result["rows"])

        # region 过滤
        result = await demo_sales_query(s, CTX, {"region": "华东"})
        assert result["summary"]["count"] == 1
        assert result["rows"][0]["revenue"] == 100000


async def test_demo_sales_query_invalid_month():
    async with async_session_factory()() as s:
        with pytest.raises(ValueError, match="invalid month"):
            await demo_sales_query(s, CTX, {"month": "abc"})
        with pytest.raises(ValueError, match="month must be 1-6"):
            await demo_sales_query(s, CTX, {"month": 0})
        with pytest.raises(ValueError, match="month must be 1-6"):
            await demo_sales_query(s, CTX, {"month": 7})


async def test_demo_sales_query_truncated_flag():
    """>50 行时 truncated=True：summary 全量、rows 预览 50 行（I1 回归保护）。"""
    async with async_session_factory()() as s:
        products = ["智能音箱", "智能手环", "智慧屏", "数据管道"]
        regions = ["华东", "华南", "华北", "东北", "西北"]
        s.add_all([
            DemoSale(
                tenant_id=CTX.tenant_id, month=month, product=product, region=region,
                units=10, revenue=1000,
            )
            for month in (1, 2, 3)
            for product in products
            for region in regions
        ])
        await s.commit()
        result = await demo_sales_query(s, CTX, {})
        assert result["truncated"] is True
        assert result["summary"]["count"] == 60
        assert result["summary"]["total_revenue"] == 60000
        assert result["summary"]["total_units"] == 600
        assert len(result["rows"]) == 50


async def test_demo_sales_query_combined_filters():
    async with async_session_factory()() as s:
        s.add_all([
            DemoSale(
                tenant_id=CTX.tenant_id, month=1, product="智能音箱", region="华东",
                units=10, revenue=1000,
            ),
            DemoSale(
                tenant_id=CTX.tenant_id, month=1, product="智能手环", region="华东",
                units=20, revenue=2000,
            ),
            DemoSale(
                tenant_id=CTX.tenant_id, month=2, product="智能音箱", region="华南",
                units=30, revenue=3000,
            ),
            DemoSale(
                tenant_id=CTX.tenant_id, month=2, product="智能音箱", region="华东",
                units=40, revenue=4000,
            ),
        ])
        await s.commit()
        result = await demo_sales_query(s, CTX, {"product": "智能音箱", "region": "华东"})
        assert result["summary"]["count"] == 2
        assert result["summary"]["total_revenue"] == 5000
        assert result["truncated"] is False
        assert all(r["product"] == "智能音箱" and r["region"] == "华东" for r in result["rows"])


async def test_demo_sales_query_empty_result():
    """合法 month 但无匹配数据：count=0、rows=[]、truncated=False。"""
    async with async_session_factory()() as s:
        s.add(DemoSale(
            tenant_id=CTX.tenant_id, month=1, product="智能音箱", region="华东",
            units=10, revenue=1000,
        ))
        await s.commit()
        result = await demo_sales_query(s, CTX, {"month": 6})
        assert result["summary"]["count"] == 0
        assert result["summary"]["total_revenue"] == 0
        assert result["summary"]["total_units"] == 0
        assert result["rows"] == []
        assert result["truncated"] is False


async def test_demo_sales_query_tenant_isolation():
    async with async_session_factory()() as s:
        s.add(DemoSale(
            tenant_id=OTHER_TENANT, month=1, product="智能音箱", region="华东",
            units=999, revenue=999999,
        ))
        s.add(DemoSale(
            tenant_id=CTX.tenant_id, month=1, product="智能音箱", region="华东",
            units=10, revenue=10000,
        ))
        await s.commit()
        result = await demo_sales_query(s, CTX, {})
        assert result["summary"]["count"] == 1
        assert result["summary"]["total_revenue"] == 10000
        assert result["summary"]["total_units"] == 10
