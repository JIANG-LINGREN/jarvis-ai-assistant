from fastapi.testclient import TestClient
from prometheus_client import generate_latest

from app.core import health as health_mod
from app.main import app

client = TestClient(app)


def test_healthz():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_readyz():
    r = client.get("/readyz")
    assert r.status_code in (200, 503)
    body = r.json()
    assert "dependencies" in body
    assert set(body["dependencies"]) == {"database", "redis"}


def test_metrics_endpoint():
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "jarvis_http_requests_total" in r.text


def test_metrics_records_500():
    """A failing route must still be counted (500s visible in metrics)."""

    async def boom():
        raise RuntimeError("boom")

    routes_before = list(app.router.routes)
    app.router.add_api_route("/boom", boom, methods=["GET"])
    try:
        failing_client = TestClient(app, raise_server_exceptions=False)
        r = failing_client.get("/boom")
        assert r.status_code == 500
    finally:
        app.router.routes[:] = routes_before

    latest = generate_latest().decode()
    assert 'jarvis_http_requests_total{method="GET",path="/boom"} 1.0' in latest


def test_readyz_degraded(monkeypatch):
    async def fake_check() -> dict:
        return {"database": False, "redis": False}

    monkeypatch.setattr("app.main.check_dependencies", fake_check)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"
    assert r.json()["dependencies"] == {"database": False, "redis": False}


async def test_check_dependencies_reports_failures(monkeypatch):
    """Probe failures are reported (never raised) and logged as warnings."""

    class BrokenDB:
        def connect(self):
            raise RuntimeError("db down")

    class BrokenRedis:
        async def ping(self):
            raise RuntimeError("redis down")

    monkeypatch.setattr(health_mod, "get_engine", lambda: BrokenDB())
    monkeypatch.setattr(health_mod, "get_redis", lambda: BrokenRedis())
    deps = await health_mod.check_dependencies()
    assert deps == {"database": False, "redis": False}


async def test_check_dependencies_success(monkeypatch):
    """DB 与 Redis 均正常 → 两项都报 True（探针各执行一次真实调用）。"""

    class FakeConn:
        """AsyncEngine.connect() 的 async context manager 等价物。"""

        def __init__(self):
            self.executed = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, stmt):
            self.executed.append(str(stmt))

    class OKRedis:
        async def ping(self):
            return True

    conn = FakeConn()

    class _FakeEngine:
        def connect(self):
            return conn

    monkeypatch.setattr(health_mod, "get_engine", lambda: _FakeEngine())
    monkeypatch.setattr(health_mod, "get_redis", lambda: OKRedis())
    deps = await health_mod.check_dependencies()
    assert deps == {"database": True, "redis": True}
    # 探针确实发了 SELECT 1，而非短路返回
    assert any("SELECT 1" in s for s in conn.executed)


def test_lifespan_startup_shutdown_runs():
    """main.lifespan：TestClient 上下文管理器必须完整执行 startup 与 shutdown。"""
    from contextlib import asynccontextmanager

    import app.main as main_module

    events = []
    original = main_module.lifespan

    @asynccontextmanager
    async def recording_lifespan(app):
        # 必须是 async generator（含 yield），asynccontextmanager 才能包装
        events.append("start")
        async with original(app):  # 委托原 lifespan：startup → yield → shutdown
            events.append("inside")
            yield
        events.append("end")

    main_module.app.router.lifespan_context = recording_lifespan
    try:
        with TestClient(app) as c:
            assert c.get("/healthz").json() == {"status": "ok"}
            assert events == ["start", "inside"]
    finally:
        main_module.app.router.lifespan_context = original
    assert events == ["start", "inside", "end"]
