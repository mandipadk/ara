"""
Health-check endpoints.

Three tiers:
* ``/health``          — basic liveness (always 200 if the process is up)
* ``/health/ready``    — readiness: verifies Supabase and D1 connectivity
* ``/health/trading``  — trading-specific: polling loop status, last poll time
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter, Request

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health")
async def liveness() -> dict[str, str]:
    """Basic liveness probe — always returns 200 if the process is up."""
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness(request: Request) -> dict[str, Any]:
    """
    Readiness probe — checks downstream dependencies.

    Returns 200 with per-dependency status even if some checks fail, so the
    caller can inspect which component is degraded.
    """
    supabase_ok = False
    d1_ok = False

    supabase = getattr(request.app.state, "supabase", None)
    d1 = getattr(request.app.state, "d1_client", None)

    if supabase is not None:
        try:
            supabase_ok = supabase.health_check()
        except Exception as exc:
            logger.warning("health.supabase_check_failed", error=str(exc))

    if d1 is not None:
        try:
            d1_ok = await d1.health_check()
        except Exception as exc:
            logger.warning("health.d1_check_failed", error=str(exc))

    all_ok = supabase_ok and d1_ok
    return {
        "status": "ok" if all_ok else "degraded",
        "checks": {
            "supabase": "ok" if supabase_ok else "failed",
            "d1": "ok" if d1_ok else "failed",
        },
    }


@router.get("/health/trading")
async def trading_health(request: Request) -> dict[str, Any]:
    """
    Trading-specific health: pipeline status, provider, last poll info.
    """
    pipeline = getattr(request.app.state, "pipeline", None)
    metrics = getattr(request.app.state, "metrics", None)

    data: dict[str, Any] = {
        "pipeline_running": False,
        "last_poll_at": None,
        "last_poll_duration_ms": None,
        "active_provider": None,
        "signals_today": 0,
    }

    if pipeline is not None:
        data["pipeline_running"] = pipeline.is_running
        data["last_poll_at"] = pipeline.last_poll_at or None
        data["last_poll_duration_ms"] = round(pipeline.last_poll_duration_ms, 2)

    if metrics is not None:
        trading = metrics.get_metrics().get("trading", {})
        data["active_provider"] = trading.get("active_provider", "")
        data["signals_today"] = trading.get("signals_today", 0)

    return data


@router.get("/health/integrity")
async def check_data_integrity(request: Request) -> dict[str, Any]:
    """
    Run data integrity checks and return a report.

    Validates D1 bar counts, gap detection, snapshot freshness,
    storage estimates, and error rates.  This endpoint is safe to
    call at any time but produces the most meaningful results
    after market close.
    """
    d1 = getattr(request.app.state, "d1_client", None)
    supabase = getattr(request.app.state, "supabase", None)

    if d1 is None or supabase is None:
        return {
            "status": "error",
            "detail": "D1 or Supabase client not initialised.",
        }

    from app.services.data_integrity import DataIntegrityChecker

    checker = DataIntegrityChecker(d1_client=d1, supabase=supabase)

    try:
        report = await checker.run_daily_check()
    except Exception as exc:
        logger.error("health.integrity_check_failed", error=str(exc))
        return {
            "status": "error",
            "detail": f"Integrity check failed: {exc}",
        }

    # Append memory report from the watchdog if available.
    watchdog = getattr(request.app.state, "watchdog", None)
    if watchdog is not None:
        try:
            report["memory"] = watchdog.get_memory_report()
        except Exception:
            pass

    # Append circuit breaker states.
    try:
        from app.services.circuit_breaker import all_breakers

        breakers = all_breakers()
        if breakers:
            report["circuit_breakers"] = breakers
    except Exception:
        pass

    return report
