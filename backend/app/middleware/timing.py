"""
Request-timing middleware (pure ASGI).

Records every request's duration, injects an ``X-Response-Time`` header,
and pushes the measurement into the in-memory ``MetricsCollector``.

This is implemented as a raw ASGI middleware (not Starlette's
``BaseHTTPMiddleware``) to avoid the known issues with streaming
responses and to minimise per-request overhead.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Callable

import structlog

from app.core.logging import request_id_ctx
from app.services.metrics import MetricsCollector

logger = structlog.get_logger(__name__)

Scope = dict[str, Any]
Receive = Callable[..., Any]
Send = Callable[..., Any]
ASGIApp = Callable[[Scope, Receive, Send], Any]


class TimingMiddleware:
    """
    Pure ASGI middleware that times HTTP requests and logs them.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()

        # Generate a unique request ID and bind it to the context var so all
        # log lines emitted during this request include it.
        rid = uuid.uuid4().hex[:12]
        request_id_ctx.set(rid)

        path = scope.get("path", "")
        method = scope.get("method", "")
        status_code = 0

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 0)
                duration_ms = (time.perf_counter() - start) * 1000

                # Inject response headers.
                headers = list(message.get("headers", []))
                headers.append((b"x-response-time", f"{duration_ms:.2f}ms".encode()))
                headers.append((b"x-request-id", rid.encode()))
                message["headers"] = headers

                # Record in metrics.
                try:
                    MetricsCollector().record_request(path, method, status_code, duration_ms)
                except Exception:
                    pass  # Never let metrics recording break a request.

                # Log at appropriate level.
                log_fn = logger.info if status_code < 400 else logger.warning
                if status_code >= 500:
                    log_fn = logger.error
                log_fn(
                    "http.request",
                    method=method,
                    path=path,
                    status=status_code,
                    duration_ms=round(duration_ms, 2),
                    request_id=rid,
                )

            await send(message)

        await self.app(scope, receive, send_wrapper)
