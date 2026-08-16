"""KB 路由单元测试：错误路径（413/400/415/404）与成功路径。

通过 ASGI TestClient + dependency_overrides（沿用 test_auth_router.py 惯例）。
ingest_document/delete_document 在 router 命名空间被 monkeypatch 隔离，不触真实 DB。
413 两条路径（size 预检 / 分块读）经直接调用覆盖——ASGI multipart 总会带上
Content-Length（size 已知），无法构造 size=None 的场景。
"""

import io
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import get_db_session
from app.core.deps import get_tenant_context
from app.core.tenant import TenantContext
from app.main import app
from app.modules.admin.models import AuditLog
from app.modules.kb import router as kb_router
from app.modules.kb.models import Document
from app.modules.kb.service import MAX_DOC_SIZE, DocTooLargeError

CTX = TenantContext(tenant_id="t1", user_id="u1", role="admin")


class StubSession:
    """路由测试用最小会话：M5-1 后 write_audit 已激活（add+flush 写审计），
    本会话桩接这些调用；add 记录审计对象，供断言 detail 使用。"""

    def __init__(self):
        self.commits = 0
        self.added: list = []

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


class FakeDoc:
    def __init__(self, filename: str):
        self.id = "d1"
        self.title = "手册"
        self.status = "ready"
        self.chunk_count = 2
        self.filename = filename


@pytest.fixture
def client():
    # 单一共享实例：路由注入的 session 与测试断言访问的必须同一对象
    session = StubSession()
    app.dependency_overrides[get_db_session] = lambda: session
    app.dependency_overrides[get_tenant_context] = lambda: CTX
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def upload_ok(monkeypatch):
    async def _fake_ingest(session, ctx, filename, content, content_type):
        return FakeDoc(filename=filename)

    monkeypatch.setattr(kb_router, "ingest_document", _fake_ingest)


def test_upload_unsupported_type_returns_415(client):
    resp = client.post(
        "/api/v1/kb/documents",
        files={"file": ("x.xml", b"<xml/>", "application/xml")},
    )
    assert resp.status_code == 415


def test_upload_empty_file_returns_400(client):
    resp = client.post(
        "/api/v1/kb/documents",
        files={"file": ("empty.md", b"", "text/markdown")},
    )
    assert resp.status_code == 400


async def test_upload_rejects_oversize_by_size_precheck():
    """file.size 已知且超限 → 不读内容直接 413（Content-Length 预检路径）。"""
    file = UploadFile(file=io.BytesIO(b"x"), filename="big.md", size=MAX_DOC_SIZE + 1)
    with pytest.raises(HTTPException) as exc_info:
        await kb_router.upload_document(file, CTX, StubSession())
    assert exc_info.value.status_code == 413


async def test_upload_rejects_oversize_by_chunked_read():
    """file.size 未知（None）→ 分块读累计超限 → 413。"""
    file = UploadFile(file=io.BytesIO(b"x" * (MAX_DOC_SIZE + 1)), filename="big.md")
    with pytest.raises(HTTPException) as exc_info:
        await kb_router.upload_document(file, CTX, StubSession())
    assert exc_info.value.status_code == 413


def test_upload_success_returns_doc_and_writes_audit(client, upload_ok):
    resp = client.post(
        "/api/v1/kb/documents",
        files={"file": ("手册.md", "# 员工手册".encode(), "text/markdown")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"id": "d1", "title": "手册", "status": "ready", "chunk_count": 2}
    # I-1/审计：kb.upload 必须带 detail.filename（集成测试依赖该字段过滤/断言）
    audit = client.app.dependency_overrides[get_db_session]().added
    assert len(audit) == 1  # write_audit 在 upload 中 add+flush，不含删除等其他审计
    entry = audit[0]
    assert isinstance(entry, AuditLog)
    assert entry.action == "kb.upload"
    assert entry.detail == {"filename": "手册.md"}
    assert entry.resource_id == "d1"
    assert entry.actor_id == "u1"


def test_upload_doc_too_large_maps_to_413(client, monkeypatch):
    """service 抛 DocTooLargeError → 路由映射为 413（文案透传）。"""

    async def _too_large(session, ctx, filename, content, content_type):
        raise DocTooLargeError("文档超过 2MB 限制")

    monkeypatch.setattr(kb_router, "ingest_document", _too_large)
    resp = client.post(
        "/api/v1/kb/documents",
        files={"file": ("big.md", b"content", "text/markdown")},
    )
    assert resp.status_code == 413
    assert resp.json()["detail"] == "文档超过 2MB 限制"


def test_list_documents_returns_docs(client, monkeypatch):
    """GET /documents 按租户过滤并按创建时间倒序。"""
    created = datetime.now(UTC)
    docs = [
        Document(
            id="d1", tenant_id="t1", uploader_id="u1",
            filename="手册.md", title="员工手册", content_type="text/markdown",
            size_bytes=120, status="ready", chunk_count=3, created_at=created,
        ),
        Document(
            id="d2", tenant_id="t-other", uploader_id="u9",
            filename="other.md", title="他租户文档", content_type="text/markdown",
            size_bytes=10, status="ready", chunk_count=1, created_at=created,
        ),
    ]

    class _Session(StubSession):
        async def execute(self, stmt):
            assert "documents" in str(stmt)
            selected = [d for d in docs if d.tenant_id == "t1"]
            selected.sort(key=lambda d: d.created_at, reverse=True)
            return _Scalars(selected)

    class _Scalars:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return self

        def all(self):
            return self._rows

    app.dependency_overrides[get_db_session] = lambda: _Session()
    try:
        resp = client.get("/api/v1/kb/documents")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0] == {
        "id": "d1", "filename": "手册.md", "title": "员工手册", "status": "ready",
        "chunk_count": 3, "size_bytes": 120, "created_at": created.isoformat(),
    }


def test_search_rejects_empty_query(client):
    resp = client.get("/api/v1/kb/search?q=%20%20")
    assert resp.status_code == 400
    assert resp.json()["detail"] == "query required"


def test_search_calls_hybrid_search_with_top_k_5(client, monkeypatch):
    """search 必须透传剥离后的 query 并固定 top_k=5。"""
    captured = {}

    async def _fake_search(session, tenant_id, query, top_k):
        captured["tenant_id"] = tenant_id
        captured["query"] = query
        captured["top_k"] = top_k
        return [{"document_id": "d1", "document_title": "手册", "snippet": "...", "score": 0.9}]

    monkeypatch.setattr(kb_router, "hybrid_search", _fake_search)
    resp = client.get("/api/v1/kb/search?q=%E5%85%A8%20%E7%90%86")
    assert resp.status_code == 200
    assert resp.json() == [{"document_id": "d1", "document_title": "手册", "snippet": "...", "score": 0.9}]
    assert captured == {"tenant_id": "t1", "query": "全 理", "top_k": 5}


def test_delete_missing_document_returns_404(client, monkeypatch):
    async def _fake_delete(session, tenant_id, document_id):
        return False

    monkeypatch.setattr(kb_router, "delete_document", _fake_delete)
    resp = client.delete("/api/v1/kb/documents/nope")
    assert resp.status_code == 404


def test_delete_success_returns_ok_and_audits(client, monkeypatch):
    async def _fake_delete(session, tenant_id, document_id):
        return True

    monkeypatch.setattr(kb_router, "delete_document", _fake_delete)
    resp = client.delete("/api/v1/kb/documents/d1")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    entries = client.app.dependency_overrides[get_db_session]().added
    assert len(entries) == 1  # 只写 kb.delete 一条审计，无其他写入
    assert entries[0].action == "kb.delete"
    assert entries[0].resource_id == "d1"
