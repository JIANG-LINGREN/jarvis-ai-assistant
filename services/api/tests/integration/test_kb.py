"""KB 集成测试（真实 Postgres）：ingest → hybrid_search → delete 全链路。

连接 dev 库（.env JARVIS_DATABASE_URL，本机 5433/jarvis）。documents 表对
tenants/users 有真实外键，因此 fixture 以固定 id 建测试租户/用户并在清理时
连同其 KB 数据一并删除（按外键顺序），不影响库内既有数据。
"""

import pytest
from sqlalchemy import delete

from app.core.db import async_session_factory, get_engine
from app.core.tenant import TenantContext
from app.modules.auth.models import Tenant, User
from app.modules.kb.models import Document, DocumentChunk
from app.modules.kb.retriever import hybrid_search
from app.modules.kb.service import delete_document, ingest_document

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
]

CTX = TenantContext(tenant_id="t-int", user_id="u-int", role="admin")


@pytest.fixture(autouse=True)
async def clean_db():
    # 每个用例独占事件循环：释放全局 engine 的 asyncpg 连接池，
    # 避免上一个 loop 的残留连接在当前 loop 上复用时抛 "Event loop is closed"。
    await get_engine().dispose()
    async with async_session_factory()() as s:
        await s.execute(delete(DocumentChunk).where(DocumentChunk.tenant_id == CTX.tenant_id))
        await s.execute(delete(Document).where(Document.tenant_id == CTX.tenant_id))
        await s.execute(delete(User).where(User.id == CTX.user_id))
        await s.execute(delete(Tenant).where(Tenant.id == CTX.tenant_id))
        s.add(Tenant(id=CTX.tenant_id, name="集成测试租户", slug="t-int", plan="enterprise"))
        await s.flush()
        s.add(User(
            id=CTX.user_id, tenant_id=CTX.tenant_id, email="u-int@test.local",
            password_hash="unused", display_name="集成测试用户", role="admin",
        ))
        await s.commit()
    yield
    async with async_session_factory()() as s:
        await s.execute(delete(DocumentChunk).where(DocumentChunk.tenant_id == CTX.tenant_id))
        await s.execute(delete(Document).where(Document.tenant_id == CTX.tenant_id))
        await s.execute(delete(User).where(User.id == CTX.user_id))
        await s.execute(delete(Tenant).where(Tenant.id == CTX.tenant_id))
        await s.commit()
    await get_engine().dispose()


async def test_ingest_and_search_roundtrip():
    async with async_session_factory()() as s:
        doc = await ingest_document(
            s, CTX, "手册.md",
            "# 员工手册\n\n年假制度：满一年 5 天，满三年 10 天，满五年 15 天。\n\n"
            "报销制度：单笔超 5000 元需总监审批。",
            "text/markdown",
        )
        assert doc.status == "ready"
        assert doc.chunk_count >= 1

        hits = await hybrid_search(s, "t-int", "年假有几天？", top_k=3)
        assert len(hits) >= 1
        assert "年假" in hits[0]["snippet"]


async def test_tenant_isolation_in_search():
    async with async_session_factory()() as s:
        await ingest_document(
            s, CTX, "机密.md", "这是租户A的机密数据，口令是 X7K9。", "text/plain"
        )
        hits = await hybrid_search(s, "t-other", "口令", top_k=3)
        assert hits == []


async def test_delete_document_removes_chunks():
    async with async_session_factory()() as s:
        doc = await ingest_document(
            s, CTX, "a.md", "内容内容内容内容内容内容内容内容内容内容", "text/plain"
        )
        ok = await delete_document(s, "t-int", doc.id)
        assert ok
        hits = await hybrid_search(s, "t-int", "内容", top_k=3)
        assert hits == []
