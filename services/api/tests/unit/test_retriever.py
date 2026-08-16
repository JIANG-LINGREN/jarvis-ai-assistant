"""KB 检索器单测：_escape_like 转义 + hybrid_search 的 RRF 融合（无真实 DB）。

FakeSession 按 stmt 的 FROM 子句与 whereclause 路由 execute：
- FROM documents → 标题查询
- FROM document_chunks 且有 where → 关键词路（ilike）
- FROM document_chunks 无 where → 向量路（cosine_distance order_by）
"""

import pytest
from prometheus_client import REGISTRY

from app.modules.kb.embeddings import KeywordFallbackEmbeddingProvider
from app.modules.kb.retriever import _escape_like, hybrid_search


def _rag_count(mode: str) -> float:
    """RAG_RETRIEVALS 某 label 的当前计数（从未累加时为 0）。"""
    return REGISTRY.get_sample_value("jarvis_rag_retrievals_total", {"mode": mode}) or 0.0


class Row:
    def __init__(self, document_id: str, content: str):
        self.document_id = document_id
        self.content = content


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def __iter__(self):
        return iter(self._rows)

    def all(self):
        return self._rows


def _where_has_column(whereclause, column_names: set[str]) -> bool:
    """遍历 where 树，判断是否对给定列名有过滤（区分向量路的 tenant 过滤与关键词路的 ilike）。"""
    from sqlalchemy.sql.expression import BinaryExpression, BooleanClauseList

    if isinstance(whereclause, BooleanClauseList):
        return any(_where_has_column(c, column_names) for c in whereclause.clauses)
    if isinstance(whereclause, BinaryExpression):
        return getattr(whereclause.left, "name", None) in column_names
    return False


class FakeSession:
    def __init__(self, vec_rows, kw_rows, title_rows):
        self.vec_rows = vec_rows
        self.kw_rows = kw_rows
        self.title_rows = title_rows  # (id, title) 元组列表
        self.queries: list[str] = []

    async def execute(self, stmt):
        froms = [getattr(f, "name", None) for f in stmt.get_final_froms()]
        if "documents" in froms:
            self.queries.append("titles")
            return FakeResult(self.title_rows)
        if "document_chunks" in froms:
            # 关键词路在 content 上有 ilike 过滤；向量路只有 tenant_id 过滤
            if stmt.whereclause is not None and _where_has_column(stmt.whereclause, {"content"}):
                self.queries.append("keyword")
                return FakeResult(self.kw_rows)
            self.queries.append("vector")
            return FakeResult(self.vec_rows)
        return FakeResult([])


class FakeVectorProvider:
    """非 KeywordFallback 的向量 provider（metrics 的 'vector' 标签分支）。"""

    async def embed(self, texts):
        return [[0.5] * 1024 for _ in texts]


def test_escape_like():
    assert _escape_like("100%_done") == r"100\%\_done"
    assert _escape_like(r"a\b") == "a\\\\b"
    assert _escape_like("plain") == "plain"
    # 反斜杠必须先转义，否则后续 %/_ 的转义结果会被第一个 replace 二次处理
    assert _escape_like("\\%") == "\\\\\\%"


async def test_hybrid_search_rrf_merges_dual_hit_scores(monkeypatch):
    """同一 chunk 向量路 + 关键词路双命中 → RRF 分数合并；其余按单路排名。"""
    session = FakeSession(
        vec_rows=[Row("d1", "共享chunk"), Row("d2", "仅向量命中")],
        kw_rows=[Row("d1", "共享chunk")],
        title_rows=[("d1", "手册"), ("d2", "报告")],
    )
    # KeywordFallback 真实实现：纯内存确定性伪向量，无网络
    monkeypatch.setattr(
        "app.modules.kb.retriever.get_embedding_provider",
        lambda: KeywordFallbackEmbeddingProvider(),
    )
    hits = await hybrid_search(session, "t1", "查询", top_k=5)

    assert [h["document_id"] for h in hits] == ["d1", "d2"]
    assert hits[0]["document_title"] == "手册"
    assert hits[0]["snippet"] == "共享chunk"
    # d1 双路各在 rank 0：1/61 + 1/61；d2 仅向量路 rank 1：1/62
    assert hits[0]["score"] == pytest.approx(2 / 61, abs=1e-4)
    assert hits[1]["score"] == pytest.approx(1 / 62, abs=1e-4)
    assert session.queries == ["vector", "keyword", "titles"]


async def test_hybrid_search_vector_label_when_provider_not_fallback(monkeypatch):
    """provider 非 KeywordFallback 实例 → 检索埋点 mode='vector'（label 确实累加）。"""
    session = FakeSession(vec_rows=[Row("d1", "内容")], kw_rows=[], title_rows=[])
    monkeypatch.setattr(
        "app.modules.kb.retriever.get_embedding_provider", lambda: FakeVectorProvider()
    )
    before = _rag_count("vector")
    hits = await hybrid_search(session, "t1", "q", top_k=5)
    assert len(hits) == 1
    assert hits[0]["document_id"] == "d1"
    # 埋点：模式判定必须是 vector（回归锁——label 逻辑改了测试立即红）
    assert _rag_count("vector") == before + 1


async def test_hybrid_search_keyword_label_when_fallback_provider(monkeypatch):
    """KeywordFallback 实例 → 检索埋点 mode='keyword'（降级路径与 vector 区分）。"""
    session = FakeSession(vec_rows=[Row("d1", "内容")], kw_rows=[], title_rows=[])
    monkeypatch.setattr(
        "app.modules.kb.retriever.get_embedding_provider",
        lambda: KeywordFallbackEmbeddingProvider(),
    )
    before = _rag_count("keyword")
    await hybrid_search(session, "t1", "q", top_k=5)
    assert _rag_count("keyword") == before + 1


async def test_hybrid_search_missing_title_falls_back_to_unknown():
    session = FakeSession(vec_rows=[Row("d9", "内容A")], kw_rows=[], title_rows=[])
    hits = await hybrid_search(session, "t1", "q", top_k=5)
    assert hits[0]["document_title"] == "未知文档"
    assert hits[0]["score"] == pytest.approx(1 / 61, abs=1e-4)


async def test_hybrid_search_no_hits_returns_empty():
    session = FakeSession(vec_rows=[], kw_rows=[], title_rows=[])
    assert await hybrid_search(session, "t1", "不存在", top_k=5) == []
    # doc_ids 为空 → 不执行标题查询
    assert "titles" not in session.queries


async def test_hybrid_search_limits_top_k():
    vec = [Row(f"d{i}", f"内容{i}") for i in range(8)]
    titles = [(f"d{i}", f"标题{i}") for i in range(8)]
    session = FakeSession(vec_rows=vec, kw_rows=[], title_rows=titles)
    hits = await hybrid_search(session, "t1", "q", top_k=3)
    assert len(hits) == 3
    assert all(h["score"] > 0 for h in hits)
