"""KB 路由单元测试：错误路径（413/400/415/404）与成功路径。

通过 ASGI TestClient + dependency_overrides（沿用 test_auth_router.py 惯例）。
ingest_document/delete_document 在 router 命名空间被 monkeypatch 隔离，不触真实 DB。
413 两条路径（size 预检 / 分块读）经直接调用覆盖——ASGI multipart 总会带上
Content-Length（size 已知），无法构造 size=None 的场景。
"""

import io

import pytest
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient

from app.core.db import get_db_session
from app.core.deps import get_tenant_context
from app.core.tenant import TenantContext
from app.main import app
from app.modules.kb import router as kb_router
from app.modules.kb.service import MAX_DOC_SIZE

CTX = TenantContext(tenant_id="t1", user_id="u1", role="admin")


class StubSession:
    """路由测试用最小会话：M5-1 后 write_audit 已激活（add+flush 写审计），
    本会话仅桩接这些调用，测试只断言 commit 次数。"""

    def __init__(self):
        self.commits = 0

    def add(self, obj):
        pass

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
    app.dependency_overrides[get_db_session] = lambda: StubSession()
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


def test_upload_success_returns_doc(client, upload_ok):
    resp = client.post(
        "/api/v1/kb/documents",
        files={"file": ("手册.md", "# 员工手册".encode(), "text/markdown")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"id": "d1", "title": "手册", "status": "ready", "chunk_count": 2}


def test_delete_missing_document_returns_404(client, monkeypatch):
    async def _fake_delete(session, tenant_id, document_id):
        return False

    monkeypatch.setattr(kb_router, "delete_document", _fake_delete)
    resp = client.delete("/api/v1/kb/documents/nope")
    assert resp.status_code == 404


def test_delete_success_returns_ok(client, monkeypatch):
    async def _fake_delete(session, tenant_id, document_id):
        return True

    monkeypatch.setattr(kb_router, "delete_document", _fake_delete)
    resp = client.delete("/api/v1/kb/documents/d1")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
