"""
Stocks API.

Provides access to the latest analysis snapshots (from Supabase) and
historical bar data (from Cloudflare D1).
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.security import verify_api_key

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/stocks", tags=["stocks"])


@router.get("", dependencies=[Depends(verify_api_key)])
async def list_stocks(
    request: Request,
    limit: int = Query(default=500, ge=1, le=600),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """List all stocks with their latest analysis snapshots."""
    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    snapshots = supabase.get_analysis_snapshots(limit=limit, offset=offset)
    return {
        "stocks": snapshots,
        "count": len(snapshots),
        "limit": limit,
        "offset": offset,
    }


@router.get("/{ticker}", dependencies=[Depends(verify_api_key)])
async def get_stock(
    ticker: str,
    request: Request,
    days: int = Query(default=7, ge=1, le=30),
) -> dict[str, Any]:
    """
    Detailed view for a single ticker.

    Returns the analysis snapshot (from Supabase) and recent bar history
    (from Cloudflare D1).
    """
    ticker = ticker.upper()

    supabase = getattr(request.app.state, "supabase", None)
    d1 = getattr(request.app.state, "d1_client", None)

    if supabase is None or d1 is None:
        raise HTTPException(status_code=503, detail="Services not available")

    # Fetch analysis snapshot.
    snapshot = supabase.get_analysis_snapshot(ticker)

    # Fetch bar history from D1.
    now_ts = int(dt.datetime.now(tz=dt.timezone.utc).timestamp())
    start_ts = now_ts - (days * 86400)
    bars = await d1.query_bars(ticker, start_ts, now_ts)

    if snapshot is None and not bars:
        raise HTTPException(status_code=404, detail=f"No data found for {ticker}")

    return {
        "ticker": ticker,
        "snapshot": snapshot,
        "bars": bars,
        "bar_count": len(bars),
    }
