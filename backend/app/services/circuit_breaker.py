"""
Generic circuit breaker pattern for external API calls.

The existing ``data_source.py`` has a bespoke breaker for Alpaca/yfinance.
This module provides a **reusable** implementation that can wrap any async
external call (D1, Supabase, Resend, third-party APIs, etc.).

States
------
* **CLOSED**    — Normal operation.  Requests flow through.
* **OPEN**      — Failure threshold exceeded.  Requests are immediately
  rejected with ``CircuitOpenError`` to avoid hammering a dead service.
* **HALF_OPEN** — Recovery timeout has elapsed.  A limited number of trial
  requests are allowed.  If they succeed the breaker resets to CLOSED;
  if they fail it returns to OPEN.

Usage::

    breaker = CircuitBreaker(name="d1", failure_threshold=3, recovery_timeout=60)

    # Context-manager style (recommended)
    async with breaker:
        result = await d1_client.execute_sql("SELECT 1")

    # Manual style
    if breaker.allow_request():
        try:
            result = await some_call()
            breaker.record_success()
        except Exception:
            breaker.record_failure()
            raise
"""

from __future__ import annotations

import enum
import time
import threading
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# ── Exceptions ──────────────────────────────────────────────────────────────


class CircuitOpenError(Exception):
    """Raised when a request is attempted while the circuit is OPEN."""

    def __init__(self, name: str, remaining_seconds: float) -> None:
        self.name = name
        self.remaining_seconds = remaining_seconds
        super().__init__(
            f"Circuit breaker '{name}' is OPEN. "
            f"Retry in {remaining_seconds:.1f}s."
        )


# ── State enum ──────────────────────────────────────────────────────────────


class State(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


# ── Circuit breaker ────────────────────────────────────────────────────────


class CircuitBreaker:
    """
    Generic circuit breaker pattern implementation.

    Thread-safe via a ``threading.Lock`` so it can be shared across tasks
    running in the same event loop.

    Parameters
    ----------
    name:
        Human-readable label for logging (e.g. ``"d1"``, ``"supabase"``).
    failure_threshold:
        Number of consecutive failures before the breaker trips OPEN.
    recovery_timeout:
        Seconds to stay OPEN before transitioning to HALF_OPEN.
    half_open_max_calls:
        Maximum concurrent trial calls allowed in the HALF_OPEN state.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 3,
        recovery_timeout: float = 60.0,
        half_open_max_calls: int = 1,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max_calls = half_open_max_calls

        self._lock = threading.Lock()
        self._state = State.CLOSED
        self._consecutive_failures = 0
        self._opened_at: float = 0.0
        self._half_open_calls = 0

        # Lifetime counters (never reset).
        self._total_successes = 0
        self._total_failures = 0
        self._total_rejected = 0
        self._last_failure_time: float = 0.0
        self._last_success_time: float = 0.0

    # ── Async context manager ───────────────────────────────────────────

    async def __aenter__(self) -> CircuitBreaker:
        """Enter the breaker — raises ``CircuitOpenError`` if not allowed."""
        if not self.allow_request():
            remaining = self._remaining_recovery()
            raise CircuitOpenError(self.name, remaining)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> bool:
        """
        Exit the breaker — record success or failure based on whether
        an exception was raised inside the ``async with`` block.

        Returns *False* so exceptions are NOT suppressed.
        """
        if exc_type is None:
            self.record_success()
        else:
            self.record_failure()
        return False

    # ── Public API ──────────────────────────────────────────────────────

    def allow_request(self) -> bool:
        """
        Check whether a request is currently permitted.

        Returns *True* if the call should proceed, *False* otherwise.
        Automatically transitions OPEN -> HALF_OPEN when the recovery
        timeout has elapsed.
        """
        with self._lock:
            if self._state == State.CLOSED:
                return True

            if self._state == State.OPEN:
                elapsed = time.monotonic() - self._opened_at
                if elapsed >= self.recovery_timeout:
                    self._state = State.HALF_OPEN
                    self._half_open_calls = 0
                    logger.info(
                        "circuit_breaker.half_open",
                        name=self.name,
                        elapsed_seconds=round(elapsed, 1),
                    )
                    self._half_open_calls += 1
                    return True
                self._total_rejected += 1
                return False

            # HALF_OPEN — allow up to half_open_max_calls.
            if self._half_open_calls < self.half_open_max_calls:
                self._half_open_calls += 1
                return True

            self._total_rejected += 1
            return False

    def record_success(self) -> None:
        """Record a successful call and reset the breaker if needed."""
        with self._lock:
            self._total_successes += 1
            self._last_success_time = time.monotonic()

            if self._state != State.CLOSED:
                logger.info(
                    "circuit_breaker.reset",
                    name=self.name,
                    previous_state=self._state.value,
                )

            self._consecutive_failures = 0
            self._state = State.CLOSED

    def record_failure(self) -> None:
        """Record a failed call; trip the breaker when threshold is hit."""
        with self._lock:
            self._total_failures += 1
            self._last_failure_time = time.monotonic()
            self._consecutive_failures += 1

            if self._state == State.HALF_OPEN:
                # Trial request failed — go back to OPEN.
                self._state = State.OPEN
                self._opened_at = time.monotonic()
                logger.warning(
                    "circuit_breaker.half_open_failed",
                    name=self.name,
                    failures=self._consecutive_failures,
                )
                return

            if self._consecutive_failures >= self.failure_threshold:
                self._state = State.OPEN
                self._opened_at = time.monotonic()
                logger.warning(
                    "circuit_breaker.opened",
                    name=self.name,
                    failures=self._consecutive_failures,
                    recovery_timeout=self.recovery_timeout,
                )

    def reset(self) -> None:
        """Manually reset the breaker to CLOSED (e.g. for admin overrides)."""
        with self._lock:
            self._state = State.CLOSED
            self._consecutive_failures = 0
            self._half_open_calls = 0
            logger.info("circuit_breaker.manual_reset", name=self.name)

    # ── Properties ──────────────────────────────────────────────────────

    @property
    def state(self) -> str:
        """Current state as a lowercase string."""
        return self._state.value

    @property
    def stats(self) -> dict[str, Any]:
        """Snapshot of breaker statistics for monitoring endpoints."""
        with self._lock:
            return {
                "name": self.name,
                "state": self._state.value,
                "consecutive_failures": self._consecutive_failures,
                "total_successes": self._total_successes,
                "total_failures": self._total_failures,
                "total_rejected": self._total_rejected,
                "failure_threshold": self.failure_threshold,
                "recovery_timeout": self.recovery_timeout,
            }

    # ── Internals ───────────────────────────────────────────────────────

    def _remaining_recovery(self) -> float:
        """Seconds remaining before the breaker transitions to HALF_OPEN."""
        if self._state != State.OPEN:
            return 0.0
        elapsed = time.monotonic() - self._opened_at
        return max(0.0, self.recovery_timeout - elapsed)

    def __repr__(self) -> str:
        return (
            f"CircuitBreaker(name={self.name!r}, state={self._state.value!r}, "
            f"failures={self._consecutive_failures}/{self.failure_threshold})"
        )


# ── Registry ────────────────────────────────────────────────────────────────
# Central registry so breakers can be discovered by the metrics/health endpoints.

_registry_lock = threading.Lock()
_registry: dict[str, CircuitBreaker] = {}


def get_or_create(
    name: str,
    failure_threshold: int = 3,
    recovery_timeout: float = 60.0,
    half_open_max_calls: int = 1,
) -> CircuitBreaker:
    """
    Return the named breaker, creating it if it does not exist.

    This ensures that callers across different modules get the *same*
    ``CircuitBreaker`` instance for a given name.
    """
    with _registry_lock:
        if name not in _registry:
            _registry[name] = CircuitBreaker(
                name=name,
                failure_threshold=failure_threshold,
                recovery_timeout=recovery_timeout,
                half_open_max_calls=half_open_max_calls,
            )
        return _registry[name]


def all_breakers() -> dict[str, dict[str, Any]]:
    """Return stats for every registered breaker — used by the metrics endpoint."""
    with _registry_lock:
        return {name: breaker.stats for name, breaker in _registry.items()}
