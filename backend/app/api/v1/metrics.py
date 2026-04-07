"""
Metrics endpoint — exposes the in-memory ``MetricsCollector`` payload,
enriched with circuit breaker status, memory report, and pipeline
service health.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.core.security import verify_api_key

router = APIRouter(prefix="/api/v1/metrics", tags=["metrics"])


@router.get("", dependencies=[Depends(verify_api_key)])
async def get_metrics(request: Request) -> dict[str, Any]:
    """
    Return the full metrics snapshot.

    Aggregates:
    - Core metrics (uptime, request counts, latency, trading stats)
    - Memory usage report from the watchdog
    - Circuit breaker states for all external APIs
    - ML inference and sentiment pipeline status
    - Log sink health
    """
    result: dict[str, Any] = {}

    # Core in-memory metrics.
    metrics = getattr(request.app.state, "metrics", None)
    if metrics is not None:
        result.update(metrics.get_metrics())
    else:
        result["error"] = "Metrics collector not initialised"

    # Memory report from the watchdog.
    watchdog = getattr(request.app.state, "watchdog", None)
    if watchdog is not None:
        try:
            result["memory"] = watchdog.get_memory_report()
        except Exception:
            result["memory"] = {"error": "Memory report unavailable"}

    # Circuit breaker states.
    try:
        from app.services.circuit_breaker import all_breakers

        breakers = all_breakers()
        if breakers:
            result["circuit_breakers"] = breakers
    except Exception:
        pass

    # ML inference status.
    ml_engine = getattr(request.app.state, "ml_engine", None)
    if ml_engine is not None:
        result["ml_inference"] = {
            "available": ml_engine.available,
            "model_name": ml_engine.model_name,
        }

    # Regime detector status.
    detector = getattr(request.app.state, "regime_detector", None)
    if detector is not None:
        result["regime"] = {
            "current": detector.regime,
            "confidence": round(detector.confidence, 4),
        }

    # Sentiment pipeline status.
    sentiment = getattr(request.app.state, "sentiment_pipeline", None)
    if sentiment is not None:
        summary = sentiment.get_sentiment_summary()
        result["sentiment"] = summary.get("pipeline", {})

    # Log sink health.
    log_sink = getattr(request.app.state, "log_sink", None)
    if log_sink is not None:
        result["log_sink"] = log_sink.stats

    return result
