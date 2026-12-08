"""Prometheus metrics for the worker (scraped on WORKER_METRICS_PORT, default 9100)."""

from prometheus_client import Counter, Gauge, Histogram, start_http_server

EVENTS = Counter("codescope_worker_events_total", "Analysis events by outcome", ["outcome"])
DURATION = Histogram(
    "codescope_worker_analysis_seconds",
    "Snapshot fetch + index + analysis duration",
    buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300),
)
IN_PROGRESS = Gauge("codescope_worker_in_progress", "Analyses currently running")
READY = Gauge("codescope_worker_ready", "1 when consuming from the broker")


def serve(port: int) -> None:
    start_http_server(port)
