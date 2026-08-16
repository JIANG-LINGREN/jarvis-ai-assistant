from fastapi.testclient import TestClient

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
