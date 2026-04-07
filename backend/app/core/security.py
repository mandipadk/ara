"""
API-key authentication dependency for FastAPI.

All ``/api/v1/*`` endpoints (except health checks) require a valid
``X-API-Key`` header whose value matches ``Settings.API_SECRET_KEY``.
"""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings


async def verify_api_key(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """
    FastAPI dependency that rejects requests without a valid API key.

    Uses ``secrets.compare_digest`` to prevent timing-based attacks.
    """
    api_key = request.headers.get("X-API-Key", "")
    expected = settings.API_SECRET_KEY.get_secret_value()

    if not api_key or not secrets.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )
