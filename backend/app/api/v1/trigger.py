"""
Cron trigger endpoint.

Called by the Cloudflare Workers cron job (or manually) to wake the Render
service and ensure the polling loop is running.  On the free tier, Render
spins down after 15 minutes of inactivity — this endpoint brings it back.
"""

from __future__ import annotations

from typing import Annotated, Any

import structlog
from fastapi import APIRouter, Depends, Request

from app.core.security import verify_api_key

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/trigger", tags=["trigger"])


@router.post("/poll", dependencies=[Depends(verify_api_key)])
async def trigger_poll(request: Request) -> dict[str, Any]:
    """
    Ensure the pipeline polling loop is running.

    If the loop is already active, this is a no-op.  If not (e.g. after a
    cold start), it kicks off ``start_polling_loop()`` as a background task.
    """
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is None:
        logger.error("trigger.pipeline_not_initialised")
        return {"status": "error", "detail": "Pipeline not initialised"}

    was_running = pipeline.is_running

    if not was_running:
        await pipeline.start_polling_loop()
        logger.info("trigger.polling_loop_started")

    return {
        "status": "ok",
        "was_already_running": was_running,
        "is_running": pipeline.is_running,
    }
