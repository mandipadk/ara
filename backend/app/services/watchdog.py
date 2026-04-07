"""
Watchdog — health monitor for the pipeline polling loop.

Runs as an ``asyncio.Task`` alongside the main pipeline.  Every 60 seconds
it checks whether ``last_poll_at`` in the bot status is fresh.  If the
pipeline appears stalled during market hours, it logs a CRITICAL event and
attempts to restart the polling loop with exponential back-off.

Safety caps:
* Max 5 restart attempts per hour.
* Back-off doubles from 30 s up to 5 min between retries.
"""

from __future__ import annotations

import asyncio
import collections
import datetime as dt
import time
from typing import TYPE_CHECKING

import psutil
import structlog

from app.core.constants import is_market_open
from app.services.email import EmailService

if TYPE_CHECKING:
    from app.services.pipeline import PipelineOrchestrator

logger = structlog.get_logger(__name__)

_CHECK_INTERVAL_SECONDS = 60
_STALE_THRESHOLD_SECONDS = 600       # 10 minutes
_MAX_RESTARTS_PER_HOUR = 5
_INITIAL_BACKOFF_SECONDS = 30.0
_MAX_BACKOFF_SECONDS = 300.0

# ── Memory monitoring thresholds ────────────────────────────────────────────
_MEMORY_WARNING_MB = 400
_MEMORY_CRITICAL_MB = 480
# Number of RSS samples to retain for trend analysis.
_MEMORY_SAMPLE_WINDOW = 60  # ~60 minutes at 1 sample/minute


class Watchdog:
    """
    Monitors the pipeline polling loop and attempts recovery when it stalls.
    """

    def __init__(
        self,
        pipeline: PipelineOrchestrator,
        email_service: EmailService,
    ) -> None:
        self._pipeline = pipeline
        self._email = email_service
        self._task: asyncio.Task[None] | None = None

        # Restart tracking
        self._restart_timestamps: list[float] = []
        self._current_backoff: float = _INITIAL_BACKOFF_SECONDS

        # Memory monitoring
        self._process = psutil.Process()
        self._memory_samples: collections.deque[tuple[float, float]] = collections.deque(
            maxlen=_MEMORY_SAMPLE_WINDOW,
        )
        self._memory_alert_sent = False

    async def start(self) -> None:
        """Start the watchdog background task."""
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._run(), name="watchdog")
        logger.info("watchdog.started")

    async def stop(self) -> None:
        """Cancel the watchdog task."""
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("watchdog.stopped")

    async def _run(self) -> None:
        """Infinite check loop."""
        while True:
            try:
                await asyncio.sleep(_CHECK_INTERVAL_SECONDS)
                await self._check()
                self._check_memory()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("watchdog.check_error", error=str(exc))

    async def _check(self) -> None:
        """Determine whether the pipeline needs a restart."""
        if not is_market_open():
            return

        if self._pipeline.is_running:
            # Pipeline task is alive — check freshness.
            last = self._pipeline.last_poll_at
            if not last:
                # No poll recorded yet; give it time.
                return

            try:
                last_dt = dt.datetime.fromisoformat(last)
            except ValueError:
                return

            age_seconds = (
                dt.datetime.now(tz=dt.timezone.utc) - last_dt.replace(tzinfo=dt.timezone.utc)
            ).total_seconds()

            if age_seconds < _STALE_THRESHOLD_SECONDS:
                # Fresh enough — reset back-off on sustained health.
                self._current_backoff = _INITIAL_BACKOFF_SECONDS
                return

            logger.critical(
                "watchdog.stale_pipeline",
                age_seconds=round(age_seconds),
                threshold=_STALE_THRESHOLD_SECONDS,
            )
        else:
            logger.warning("watchdog.pipeline_not_running")

        await self._attempt_restart()

    async def _attempt_restart(self) -> None:
        """Try to restart the pipeline with back-off and hourly cap."""
        now = time.monotonic()

        # Prune restart timestamps older than 1 hour.
        self._restart_timestamps = [
            ts for ts in self._restart_timestamps if now - ts < 3600
        ]

        if len(self._restart_timestamps) >= _MAX_RESTARTS_PER_HOUR:
            logger.error(
                "watchdog.restart_cap_reached",
                restarts_in_hour=len(self._restart_timestamps),
            )
            self._email.send_system_alert(
                "Pipeline restart cap reached",
                f"The watchdog has attempted {_MAX_RESTARTS_PER_HOUR} restarts in the "
                f"past hour and will stop trying.  Manual intervention required.",
            )
            return

        logger.warning(
            "watchdog.restarting_pipeline",
            backoff_seconds=self._current_backoff,
        )

        await asyncio.sleep(self._current_backoff)

        try:
            await self._pipeline.stop_polling_loop()
            await self._pipeline.start_polling_loop()
            self._restart_timestamps.append(time.monotonic())
            logger.info("watchdog.pipeline_restarted")

            self._email.send_system_alert(
                "Pipeline restarted by watchdog",
                f"The polling loop was stale and has been restarted "
                f"(attempt {len(self._restart_timestamps)} this hour).",
            )
        except Exception as exc:
            logger.error("watchdog.restart_failed", error=str(exc))

        # Exponential back-off (capped).
        self._current_backoff = min(self._current_backoff * 2, _MAX_BACKOFF_SECONDS)

    # ── Memory monitoring ───────────────────────────────────────────────

    def _check_memory(self) -> None:
        """
        Sample RSS memory and react to threshold breaches.

        Called once per ``_CHECK_INTERVAL_SECONDS`` (60 s) from the main loop.
        """
        try:
            mem_info = self._process.memory_info()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return

        rss_mb = mem_info.rss / (1024 * 1024)
        now = time.monotonic()
        self._memory_samples.append((now, rss_mb))

        if rss_mb > _MEMORY_CRITICAL_MB:
            logger.critical(
                "watchdog.memory_critical",
                rss_mb=round(rss_mb, 1),
                threshold_mb=_MEMORY_CRITICAL_MB,
            )
            if not self._memory_alert_sent:
                self._email.send_system_alert(
                    "CRITICAL: Memory usage exceeds safe threshold",
                    f"RSS memory is {rss_mb:.1f} MB (threshold: {_MEMORY_CRITICAL_MB} MB). "
                    f"The process may be approaching OOM.  Consider restarting.",
                )
                self._memory_alert_sent = True
        elif rss_mb > _MEMORY_WARNING_MB:
            logger.warning(
                "watchdog.memory_warning",
                rss_mb=round(rss_mb, 1),
                threshold_mb=_MEMORY_WARNING_MB,
            )
            # Reset the critical alert flag so it can fire again if memory
            # dips below critical and then rises back above it.
            self._memory_alert_sent = False
        else:
            self._memory_alert_sent = False

    def get_memory_report(self) -> dict:
        """
        Return a snapshot of memory metrics and trend analysis.

        Used by health/metrics endpoints to surface memory information.
        """
        try:
            mem_info = self._process.memory_info()
            current_rss_mb = round(mem_info.rss / (1024 * 1024), 2)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            current_rss_mb = 0.0

        samples = list(self._memory_samples)
        trend = "stable"
        growth_rate_mb_per_min = 0.0

        if len(samples) >= 5:
            # Simple linear trend: compare average of first quarter vs last quarter.
            quarter = max(1, len(samples) // 4)
            early = [s[1] for s in samples[:quarter]]
            late = [s[1] for s in samples[-quarter:]]
            avg_early = sum(early) / len(early)
            avg_late = sum(late) / len(late)

            # Time span in minutes.
            time_span_min = (samples[-1][0] - samples[0][0]) / 60
            if time_span_min > 0:
                growth_rate_mb_per_min = round(
                    (avg_late - avg_early) / time_span_min, 4,
                )

            if growth_rate_mb_per_min > 0.5:
                trend = "growing"
            elif growth_rate_mb_per_min < -0.5:
                trend = "shrinking"

        return {
            "current_rss_mb": current_rss_mb,
            "warning_threshold_mb": _MEMORY_WARNING_MB,
            "critical_threshold_mb": _MEMORY_CRITICAL_MB,
            "samples_collected": len(samples),
            "trend": trend,
            "growth_rate_mb_per_min": growth_rate_mb_per_min,
        }
