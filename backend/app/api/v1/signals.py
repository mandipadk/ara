"""
Trade signals API.

Exposes signals stored in Supabase so the dashboard can display recent
alerts.
"""

from __future__ import annotations

from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.security import verify_api_key

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/signals", tags=["signals"])


@router.get("", dependencies=[Depends(verify_api_key)])
async def list_signals(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List recent trade signals."""
    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    signals = supabase.get_signals(limit=limit, offset=offset)
    return {
        "signals": signals,
        "count": len(signals),
        "limit": limit,
        "offset": offset,
    }


@router.get("/{signal_id}", dependencies=[Depends(verify_api_key)])
async def get_signal(
    signal_id: str,
    request: Request,
) -> dict[str, Any]:
    """Fetch a single signal by ID."""
    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    signal = supabase.get_signal_by_id(signal_id)
    if signal is None:
        raise HTTPException(status_code=404, detail="Signal not found")
    return signal
