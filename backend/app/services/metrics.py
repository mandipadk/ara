"""
In-memory metrics collector.

Lightweight alternative to Prometheus for the Render free tier.  Keeps
request timings in a bounded deque and exposes percentile calculations.
System resource usage is read from *psutil* on demand.
"""

from __future__ import annotations

import collections
import statistics
import time
from dataclasses import dataclass, field
from typing import Any

import psutil
import structlog

logger = structlog.get_logger(__name__)

# Maximum number of latency samples to retain.
_MAX_LATENCY_SAMPLES = 10_000


@dataclass
class _EndpointStats:
    """Counters for a single endpoint + method combination."""

    total: int = 0
    by_status: dict[int, int] = field(default_factory=dict)


class MetricsCollector:
    """
    Singleton that accumulates request/response metrics and trading-specific
    counters.  The ``/api/v1/metrics`` endpoint reads from this object.
    """

    _instance: MetricsCollector | None = None

    def __new__(cls) -> MetricsCollector:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialise()
        return cls._instance

    def _initialise(self) -> None:
        """Set up internal state (called once via __new__)."""
        self._latencies: collections.deque[float] = collections.deque(
            maxlen=_MAX_LATENCY_SAMPLES
        )
        self._endpoints: dict[str, _EndpointStats] = {}
        self._started_at: float = time.time()

        # Trading-specific counters.
        self.last_poll_at: str = ""
        self.last_poll_duration_ms: float = 0.0
        self.signals_today: int = 0
        self.errors_today: int = 0
        self.total_polls: int = 0
        self.active_provider: str = ""

    # ── Recording ────────────────────────────────────────────────────────

    def record_request(
        self,
        endpoint: str,
        method: str,
        status: int,
        duration_ms: float,
    ) -> None:
        """Record one HTTP request."""
        key = f"{method} {endpoint}"
        if key not in self._endpoints:
            self._endpoints[key] = _EndpointStats()

        stats = self._endpoints[key]
        stats.total += 1
        stats.by_status[status] = stats.by_status.get(status, 0) + 1
        self._latencies.append(duration_ms)

    def record_poll(self, duration_ms: float, provider: str) -> None:
        """Record one pipeline polling cycle."""
        import datetime as dt

        self.last_poll_at = dt.datetime.now(tz=dt.timezone.utc).isoformat()
        self.last_poll_duration_ms = duration_ms
        self.total_polls += 1
        self.active_provider = provider

    def record_signal(self) -> None:
        """Increment the daily signal counter."""
        self.signals_today += 1

    def record_error(self) -> None:
        """Increment the daily error counter."""
        self.errors_today += 1

    def reset_daily_counters(self) -> None:
        """Reset counters that accumulate per trading day."""
        self.signals_today = 0
        self.errors_today = 0

    # ── Querying ─────────────────────────────────────────────────────────

    def get_metrics(self) -> dict[str, Any]:
        """
        Build the full metrics payload.

        Includes request stats, latency percentiles, trading counters, and
        system resource usage.
        """
        latency_list = list(self._latencies)
        latency_stats: dict[str, float] = {}
        if latency_list:
            sorted_lat = sorted(latency_list)
            latency_stats = {
                "p50_ms": round(_percentile(sorted_lat, 50), 2),
                "p95_ms": round(_percentile(sorted_lat, 95), 2),
                "p99_ms": round(_percentile(sorted_lat, 99), 2),
                "mean_ms": round(statistics.mean(sorted_lat), 2),
                "max_ms": round(max(sorted_lat), 2),
                "sample_count": len(sorted_lat),
            }

        # Flatten endpoint stats.
        endpoint_data: dict[str, Any] = {}
        for key, stats in self._endpoints.items():
            endpoint_data[key] = {
                "total": stats.total,
                "by_status": stats.by_status,
            }

        # System metrics.
        process = psutil.Process()
        mem_info = process.memory_info()
        system_metrics = {
            "memory_rss_mb": round(mem_info.rss / (1024 * 1024), 2),
            "memory_vms_mb": round(mem_info.vms / (1024 * 1024), 2),
            "cpu_percent": process.cpu_percent(interval=0),
            "thread_count": process.num_threads(),
        }

        return {
            "uptime_seconds": round(time.time() - self._started_at, 1),
            "latency": latency_stats,
            "endpoints": endpoint_data,
            "trading": {
                "last_poll_at": self.last_poll_at,
                "last_poll_duration_ms": round(self.last_poll_duration_ms, 2),
                "total_polls": self.total_polls,
                "signals_today": self.signals_today,
                "errors_today": self.errors_today,
                "active_provider": self.active_provider,
            },
            "system": system_metrics,
        }


def _percentile(sorted_data: list[float], pct: float) -> float:
    """Compute the *pct*-th percentile from a pre-sorted list."""
    if not sorted_data:
        return 0.0
    idx = (pct / 100) * (len(sorted_data) - 1)
    lower = int(idx)
    upper = lower + 1
    if upper >= len(sorted_data):
        return sorted_data[-1]
    frac = idx - lower
    return sorted_data[lower] + frac * (sorted_data[upper] - sorted_data[lower])
