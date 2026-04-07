"""
Authentication middleware.

Checks the ``X-API-Key`` header on all ``/api/v1/*`` routes except health
endpoints.  Returns 401 Unauthorized if the key is missing or invalid.

This is a pure ASGI middleware so it runs before any FastAPI dependency
injection.
"""

from __future__ import annotations

import json
import secrets
from typing import Any, Callable

import structlog

logger = structlog.get_logger(__name__)

Scope = dict[str, Any]
Receive = Callable[..., Any]
Send = Callable[..., Any]
ASGIApp = Callable[[Scope, Receive, Send], Any]

# Paths that do NOT require authentication.
_PUBLIC_PREFIXES = (
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
)


class AuthMiddleware:
    """
    ASGI middleware that enforces API-key authentication on ``/api/v1/*``
    routes (excluding health checks and docs).
    """

    def __init__(self, app: ASGIApp, api_secret_key: str) -> None:
        self.app = app
        self._expected_key = api_secret_key

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path: str = scope.get("path", "")

        # Allow public paths through without auth.
        if any(path.startswith(prefix) for prefix in _PUBLIC_PREFIXES):
            await self.app(scope, receive, send)
            return

        # Only protect /api/v1/* paths.
        if not path.startswith("/api/v1"):
            await self.app(scope, receive, send)
            return

        # Extract X-API-Key from headers.
        headers = dict(scope.get("headers", []))
        api_key = headers.get(b"x-api-key", b"").decode()

        if not api_key or not secrets.compare_digest(api_key, self._expected_key):
            logger.warning("auth.rejected", path=path)
            await self._send_401(send)
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _send_401(send: Send) -> None:
        """Emit a 401 Unauthorized response."""
        body = json.dumps({"detail": "Invalid or missing API key"}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
