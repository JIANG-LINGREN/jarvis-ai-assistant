"""Metrics stubs (completed in M5-4)."""
from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter("jarvis_http_requests_total", "HTTP requests", ["method", "path"])
REQUEST_LATENCY = Histogram(
    "jarvis_http_request_duration_seconds", "HTTP latency", ["method", "path"]
)
