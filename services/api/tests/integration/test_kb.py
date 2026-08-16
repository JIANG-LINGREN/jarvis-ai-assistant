"""KB 集成测试（真实 Postgres）：ingest → hybrid_search → delete 全链路。

必须连接独立测试库 jarvis_test 运行（M6-1 起 conftest 安全阀拒绝非测试库，
TRUNCATE 会清空业务表，绝不允许连 dev 库 jarvis）：
  cd services/api
  JARVIS_DATABASE_URL=postgresql+asyncpg://jarvis:jarvis@localhost:5433/jarvis_test \
    ../../.venv/Scripts/python -m pytest tests/integration -v --no-cov
documents 表对 tenants/users 有真实外键，fixture 以固定 id 建测试租户/用户并
在清理时连同其 KB 数据一并删除（按外键顺序）。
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


async def test_search_escapes_wildcards():
    """ILIKE 通配符转义：q='%' 只按字面匹配，关键词路不命中（分数仅向量路单路贡献）。

    断言上界推导（对任意 chunk 数与任意排名严格成立）：
    - 转义生效 ⇒ 关键词路为空，每 chunk 分数至多来自单路位置 0 → max = 1/61 ≈ 0.01639；
    - 转义失效（'%%%' 匹配全部）⇒ 每 chunk 双路贡献，两路排名均 ∈ [0, top_k*4-1]=[0,11]
      → min 合并分 = 1/72 + 1/72 ≈ 0.02778 > 0.0165。
    因此断言 all(score < 0.0165) 可判别且不会误绿（注：2/61≈0.0328 上界不够——两路
    排名不同时合并分可低于 2/61 却仍为双路贡献，存在误绿窗口）。
    向量路对 '%' 仍有确定性伪向量故 hits 非空（RRF 分数只由排名决定，与相似度幅值无关，
    token 哈希碰撞最多改变排名，无法把分数推到 1/61 以上，故无误红）。
    """
    async with async_session_factory()() as s:
        await ingest_document(
            s, CTX, "手册.md",
            "# 员工手册\n\n" + "年假制度：满一年 5 天。\n\n" * 40,
            "text/markdown",
        )
        hits = await hybrid_search(s, "t-int", "%", top_k=3)
        assert hits, "向量路应仍命中"
        assert len(hits) <= 3
        assert all(h["score"] < 0.0165 for h in hits), "关键词路必须被转义，分数只能来自向量路"


async def test_ingest_falls_back_on_embedding_error(monkeypatch):
    """provider.embed 抛错 → 降级 KeywordFallback → doc 仍入库 status='ready'。"""

    class BrokenProvider:
        async def embed(self, texts):
            raise RuntimeError("embedding api down")

    monkeypatch.setattr("app.modules.kb.service.get_embedding_provider", lambda: BrokenProvider())
    async with async_session_factory()() as s:
        doc = await ingest_document(s, CTX, "降级.md", "降级路径测试内容。", "text/plain")
        assert doc.status == "ready"
        assert doc.chunk_count >= 1
        hits = await hybrid_search(s, "t-int", "降级", top_k=3)
        assert hits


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
