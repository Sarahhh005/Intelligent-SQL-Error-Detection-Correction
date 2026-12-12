"""Send a batch job's metrics to the Prometheus Pushgateway.

Batch jobs (Silver, sessions/mining, ML training, Gold) finish before Prometheus could
scrape them, so they push their numbers to the Pushgateway, which Prometheus scrapes.
Each numeric value becomes a gauge ``pipeline_<job>_<name>``, plus
``pipeline_<job>_last_success_unixtime``.

Off when PUSHGATEWAY_URL is not set (laptop runs). Never fails the job: a monitoring
problem is printed, not raised.
"""
from __future__ import annotations

import os
import re
import time


def _metric_name(job: str, key: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", f"pipeline_{job}_{key}").lower()


def numeric_items(metrics: dict):
    """Yield (key, float) for the numeric values of a (possibly nested) metrics dict."""
    for key, value in metrics.items():
        if isinstance(value, bool):
            yield key, float(value)
        elif isinstance(value, (int, float)):
            yield key, float(value)
        elif isinstance(value, dict):
            for sub, v in numeric_items(value):
                yield f"{key}_{sub}", v


def push_metrics(job: str, metrics: dict, url: str | None = None) -> bool:
    url = url or os.getenv("PUSHGATEWAY_URL", "")
    if not url:
        return False
    try:
        from prometheus_client import CollectorRegistry, Gauge, push_to_gateway

        registry = CollectorRegistry()
        for key, value in numeric_items(metrics):
            Gauge(_metric_name(job, key), f"{job} batch metric {key}", registry=registry).set(value)
        Gauge(_metric_name(job, "last_success_unixtime"), f"{job} last successful run",
              registry=registry).set(time.time())
        push_to_gateway(url, job=f"pipeline_{job}", registry=registry, timeout=5)
        return True
    except Exception as exc:  # monitoring must never break the pipeline
        print(f"could not push {job} metrics to {url}: {exc}")
        return False
