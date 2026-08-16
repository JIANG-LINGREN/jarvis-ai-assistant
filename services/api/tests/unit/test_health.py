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
