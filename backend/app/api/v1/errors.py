"""
Error tracking API.

Provides CRUD access to the error_groups and error_events tables stored
in Supabase, powering the dashboard's error-tracking panel.
"""

from __future__ import annotations

from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from app.core.security import verify_api_key

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/errors", tags=["errors"])


@router.get("/groups", dependencies=[Depends(verify_api_key)])
async def list_error_groups(
    request: Request,
    status: str | None = Query(default=None, description="Filter: unresolved, resolved, ignored"),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """List error groups, optionally filtered by status."""
    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    groups = supabase.get_error_groups(status=status, limit=limit)
    return {
        "groups": groups,
        "count": len(groups),
    }


@router.get("/groups/{group_id}", dependencies=[Depends(verify_api_key)])
async def get_error_group(
    group_id: int,
    request: Request,
) -> dict[str, Any]:
    """Fetch a single error group with its most recent events."""
    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    group = supabase.get_error_group_with_events(group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Error group not found")
    return group


@router.patch("/groups/{group_id}", dependencies=[Depends(verify_api_key)])
async def update_error_group(
    group_id: int,
    request: Request,
    status: str = Body(..., embed=True, description="New status: resolved | ignored | unresolved"),
) -> dict[str, Any]:
    """Update the status of an error group."""
    if status not in ("resolved", "ignored", "unresolved"):
        raise HTTPException(
            status_code=400,
            detail="Status must be one of: resolved, ignored, unresolved",
        )

    supabase = getattr(request.app.state, "supabase", None)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase not available")

    success = supabase.update_error_group_status(group_id, status)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to update error group")

    return {"id": group_id, "status": status}
