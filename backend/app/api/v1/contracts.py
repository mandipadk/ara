"""
Government Contracts API — Phase 4 alpha signal endpoints.

Exposes government contract data, momentum metrics, and leaderboards
fetched from USASpending.gov and stored in Cloudflare D1.
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.security import verify_api_key
from app.services.contracts import ContractService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/contracts", tags=["contracts"])


def _get_contract_service(request: Request) -> ContractService:
    """
    Extract the ``ContractService`` from app state.

    Raises HTTP 503 if the service has not been initialised yet.
    """
    service: ContractService | None = getattr(
        request.app.state, "contract_service", None
    )
    if service is None:
        raise HTTPException(
            status_code=503,
            detail="Contract service not available",
        )
    return service


@router.get("")
async def list_contracts(
    request: Request,
    ticker: str | None = Query(default=None, description="Filter by stock ticker"),
    agency: str | None = Query(default=None, description="Filter by awarding agency (partial match)"),
    min_amount: float | None = Query(default=None, ge=0, description="Minimum contract amount (USD)"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum results to return"),
) -> dict[str, Any]:
    """
    List recent government contracts with optional filters.

    Returns contracts from the ``gov_contracts`` D1 table, sorted by
    award date descending.  Supports filtering by ticker, agency, and
    minimum amount.
    """
    service = _get_contract_service(request)

    try:
        contracts = await service.query_contracts(
            ticker=ticker,
            agency=agency,
            min_amount=min_amount,
            limit=limit,
        )
    except Exception as exc:
        logger.error("api.contracts.list_error", error=str(exc))
        raise HTTPException(status_code=500, detail="Failed to query contracts")

    return {
        "contracts": contracts,
        "count": len(contracts),
        "filters": {
            "ticker": ticker,
            "agency": agency,
            "min_amount": min_amount,
        },
        "limit": limit,
    }


@router.get("/momentum")
async def get_contract_momentum(
    request: Request,
    ticker: str | None = Query(default=None, description="Filter by stock ticker"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum results to return"),
) -> dict[str, Any]:
    """
    Get contract momentum metrics (30/60/90 day windows).

    Returns per-ticker momentum data including contract counts, total
    values, and velocity (acceleration of contract wins).  Sorted by
    velocity descending.
    """
    service = _get_contract_service(request)

    try:
        momentum = await service.query_momentum(ticker=ticker, limit=limit)
    except Exception as exc:
        logger.error("api.contracts.momentum_error", error=str(exc))
        raise HTTPException(
            status_code=500, detail="Failed to query contract momentum"
        )

    return {
        "momentum": momentum,
        "count": len(momentum),
        "filters": {"ticker": ticker},
        "limit": limit,
    }


@router.get("/leaders")
async def get_contract_leaders(
    request: Request,
    days: int = Query(default=30, ge=1, le=365, description="Lookback period in days"),
    limit: int = Query(default=20, ge=1, le=100, description="Maximum results to return"),
) -> dict[str, Any]:
    """
    Top companies by contract wins in the given period.

    Returns an aggregated leaderboard sorted by total contract value
    descending.  Each entry includes contract count, total value,
    average impact score, and latest award date.
    """
    service = _get_contract_service(request)

    try:
        leaders = await service.query_leaders(days=days, limit=limit)
    except Exception as exc:
        logger.error("api.contracts.leaders_error", error=str(exc))
        raise HTTPException(
            status_code=500, detail="Failed to query contract leaders"
        )

    return {
        "leaders": leaders,
        "count": len(leaders),
        "days": days,
        "limit": limit,
    }


@router.post("/refresh", dependencies=[Depends(verify_api_key)])
async def trigger_contract_refresh(request: Request) -> dict[str, Any]:
    """
    Manually trigger a contract data refresh.

    Runs the full daily pipeline: fetch from USASpending.gov, resolve
    entities, score contracts, store to D1, update momentum, and send
    alerts.  Normally this runs on a daily schedule.

    Requires a valid API key (``X-API-Key`` header).
    """
    service = _get_contract_service(request)

    try:
        summary = await service.run_daily_fetch()
    except Exception as exc:
        logger.error("api.contracts.refresh_error", error=str(exc))
        raise HTTPException(
            status_code=500, detail="Contract refresh failed"
        )

    return {
        "status": "completed",
        "summary": summary,
    }
