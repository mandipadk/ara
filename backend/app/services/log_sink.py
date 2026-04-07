"""
Supabase log sink — structlog processor that persists WARNING+ events.

Captures log events at WARNING level and above, queues them in an
``asyncio.Queue``, and flushes them to the Supabase ``app_logs`` table
via a background task.  This ensures that logging never blocks the
main event loop even if Supabase is slow or temporarily unreachable.

Integration
-----------
Add to structlog's processor chain **before** the formatter::

    from app.services.log_sink import SupabaseLogSink

    sink = SupabaseLogSink(supabase_client)
    await sink.start()

    structlog.configure(
        processors=[
            ...,
            sink,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        ...
    )

On shutdown::

    await sink.stop()
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# Log levels at or above WARNING (30) are captured.
_MIN_LEVEL = logging.WARNING

# Maximum queue depth — once exceeded, oldest entries are silently dropped
# to protect memory under a log storm.
_MAX_QUEUE_SIZE = 2000

# How many log records to flush in a single batch insert attempt.
_FLUSH_BATCH_SIZE = 50

# Seconds between flush cycles.
_FLUSH_INTERVAL_SECONDS = 5.0


class SupabaseLogSink:
    """
    structlog processor that captures WARNING+ events and writes them
    to the Supabase ``app_logs`` table asynchronously.

    Implements the structlog processor interface (``__call__``) and
    manages a background asyncio task for non-blocking writes.
    """

    def __init__(self, supabase: Any) -> None:
        self._supabase = supabase
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=_MAX_QUEUE_SIZE,
        )
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._dropped_count = 0

    # ── structlog processor interface ───────────────────────────────────

    def __call__(
        self,
        _logger: Any,
        method_name: str,
        event_dict: structlog.types.EventDict,
    ) -> structlog.types.EventDict:
        """
        structlog processor hook.

        Inspects the log level; if WARNING or above, enqueues a copy of
        the event dict for background persistence.  Always returns the
        event dict unmodified so downstream processors still run.
        """
        level_str = event_dict.get("level", method_name).upper()
        numeric_level = _level_to_int(level_str)

        if numeric_level >= _MIN_LEVEL and self._running:
            record = {
                "level": level_str.lower(),
                "event_type": str(event_dict.get("event", "")),
                "message": _build_message(event_dict),
                "context": _extract_context(event_dict),
                "created_at": event_dict.get(
                    "timestamp",
                    dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                ),
            }
            try:
                self._queue.put_nowait(record)
            except asyncio.QueueFull:
                # Silently drop the oldest entry and retry.
                try:
                    self._queue.get_nowait()
                    self._dropped_count += 1
                except asyncio.QueueEmpty:
                    pass
                try:
                    self._queue.put_nowait(record)
                except asyncio.QueueFull:
                    self._dropped_count += 1

        return event_dict

    # ── Lifecycle ───────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the background flush task."""
        if self._task and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._flush_loop(), name="log_sink")

    async def stop(self) -> None:
        """
        Stop the background task and flush remaining queued records.
        """
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

        # Best-effort final flush.
        await self._flush_batch()

    # ── Background flushing ─────────────────────────────────────────────

    async def _flush_loop(self) -> None:
        """Periodically drain the queue and write to Supabase."""
        while True:
            try:
                await asyncio.sleep(_FLUSH_INTERVAL_SECONDS)
                await self._flush_batch()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Must never crash the background task — log and continue.
                # Use stdlib directly to avoid re-entrant loop with structlog.
                logging.getLogger(__name__).debug(
                    "log_sink.flush_error: %s", str(exc),
                )

    async def _flush_batch(self) -> None:
        """Drain up to ``_FLUSH_BATCH_SIZE`` records and write them."""
        batch: list[dict[str, Any]] = []
        while len(batch) < _FLUSH_BATCH_SIZE:
            try:
                record = self._queue.get_nowait()
                batch.append(record)
            except asyncio.QueueEmpty:
                break

        if not batch:
            return

        for record in batch:
            try:
                self._supabase.insert_app_log(
                    level=record["level"],
                    event_type=record["event_type"],
                    message=record["message"],
                    context=record.get("context"),
                )
            except Exception:
                # Swallow — we never let log persistence failures cascade.
                pass

    # ── Stats ───────────────────────────────────────────────────────────

    @property
    def stats(self) -> dict[str, Any]:
        """Diagnostic info for the metrics endpoint."""
        return {
            "queue_size": self._queue.qsize(),
            "max_queue_size": _MAX_QUEUE_SIZE,
            "dropped_count": self._dropped_count,
            "running": self._running,
        }


# ── Helpers ─────────────────────────────────────────────────────────────────


def _level_to_int(level: str) -> int:
    """Convert a structlog level string to a stdlib numeric level."""
    return getattr(logging, level.upper(), 0)


def _build_message(event_dict: structlog.types.EventDict) -> str:
    """Build a human-readable message string from the event dict."""
    event = str(event_dict.get("event", ""))
    error = event_dict.get("error")
    if error:
        return f"{event}: {error}"[:2000]
    return event[:2000]


def _extract_context(event_dict: structlog.types.EventDict) -> dict[str, Any]:
    """
    Pull relevant context keys out of the event dict.

    Excludes internal structlog keys and the main event/level fields
    to keep the stored context focused.
    """
    _SKIP_KEYS = frozenset({
        "event", "level", "logger", "logger_name", "timestamp",
        "_record", "_from_structlog",
    })
    ctx: dict[str, Any] = {}
    for key, value in event_dict.items():
        if key in _SKIP_KEYS:
            continue
        # Ensure values are JSON-serializable.
        try:
            if isinstance(value, (str, int, float, bool, type(None))):
                ctx[key] = value
            else:
                ctx[key] = str(value)
        except Exception:
            ctx[key] = "<unserializable>"
    return ctx
