"""
Error-tracking middleware.

Catches unhandled exceptions that bubble up past the route handlers,
computes a stable fingerprint, and records the error in Supabase's
``error_groups`` / ``error_events`` tables for the dashboard.

The fingerprint is a SHA-256 of ``exception_class + module + function +
normalised_message``, so identical errors are grouped together.
"""

from __future__ import annotations

import hashlib
import re
import traceback
from typing import Any, Callable

import structlog

from app.core.logging import request_id_ctx

logger = structlog.get_logger(__name__)

Scope = dict[str, Any]
Receive = Callable[..., Any]
Send = Callable[..., Any]
ASGIApp = Callable[[Scope, Receive, Send], Any]

# Regex that strips numbers, hex strings, and UUIDs from error messages so
# that messages differing only in IDs still share a fingerprint.
_NORMALISE_RE = re.compile(r"[0-9a-fA-F\-]{8,}|\d+")


class ErrorTrackingMiddleware:
    """
    Pure ASGI middleware that records unhandled exceptions in Supabase.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        try:
            await self.app(scope, receive, send)
        except Exception as exc:
            # Log immediately.
            tb_str = traceback.format_exc()
            logger.error(
                "unhandled_exception",
                error=str(exc),
                exc_type=type(exc).__name__,
                traceback=tb_str[:2000],
            )

            # Build fingerprint.
            fingerprint = _build_fingerprint(exc, tb_str)
            rid = request_id_ctx.get("")

            # Record in Supabase (best-effort — if this fails we still re-raise).
            try:
                # Access app state via scope (ASGI passes the app reference).
                app_instance = scope.get("app")
                supabase = getattr(app_instance.state, "supabase", None) if app_instance else None
                if supabase is not None:
                    group_id = supabase.insert_error_group(
                        fingerprint=fingerprint,
                        error_type=type(exc).__name__,
                        message=str(exc)[:500],
                        severity="critical",
                    )
                    if group_id is not None:
                        supabase.insert_error_event(
                            group_id=group_id,
                            traceback=tb_str,
                            context={
                                "path": scope.get("path", ""),
                                "method": scope.get("method", ""),
                            },
                            request_id=rid,
                        )
            except Exception as tracking_exc:
                logger.error("error_tracking.failed", error=str(tracking_exc))

            # Re-raise so FastAPI's default handler returns a 500.
            raise


def _build_fingerprint(exc: Exception, tb_str: str) -> str:
    """
    Compute a stable SHA-256 fingerprint for an exception.

    Components: exception class name, originating module+function (from the
    last frame of the traceback), and a normalised version of the message.
    """
    exc_class = type(exc).__name__

    # Extract the last Python frame from the traceback.
    module = ""
    function = ""
    frames = traceback.extract_tb(exc.__traceback__)
    if frames:
        last_frame = frames[-1]
        module = last_frame.filename or ""
        function = last_frame.name or ""

    normalised_msg = _NORMALISE_RE.sub("N", str(exc))

    raw = f"{exc_class}:{module}:{function}:{normalised_msg}"
    return hashlib.sha256(raw.encode()).hexdigest()
