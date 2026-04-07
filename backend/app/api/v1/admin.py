"""
Admin endpoints for operational tasks.

All endpoints require API-key authentication.
"""

from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter, Depends, Request

from app.core.security import verify_api_key

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.post("/rollback-model", dependencies=[Depends(verify_api_key)])
async def rollback_model(request: Request) -> dict[str, Any]:
    """
    Roll back the active ML model to the previous version.

    Uses the ``ModelRegistry`` to revert to the prior cached version
    and re-initialises the inference engine.
    """
    logger.info("admin.rollback_model_requested")

    model_registry = getattr(request.app.state, "model_registry", None)
    ml_engine = getattr(request.app.state, "ml_engine", None)

    if model_registry is None or ml_engine is None:
        return {
            "status": "error",
            "message": "ML subsystem not initialised.",
        }

    model_name = ml_engine.model_name
    success = await model_registry.rollback(model_name)

    if not success:
        return {
            "status": "error",
            "message": f"No prior version available for model '{model_name}'.",
            "model_info": model_registry.get_model_info(),
        }

    # Re-initialise the inference engine with the rolled-back version.
    await ml_engine.initialize()

    return {
        "status": "ok",
        "message": f"Model '{model_name}' rolled back successfully.",
        "model_info": model_registry.get_model_info(),
    }


@router.get("/model-info", dependencies=[Depends(verify_api_key)])
async def get_model_info(request: Request) -> dict[str, Any]:
    """
    Return model registry info: active versions, cache status, manifest.
    """
    model_registry = getattr(request.app.state, "model_registry", None)
    ml_engine = getattr(request.app.state, "ml_engine", None)

    info: dict[str, Any] = {"status": "ok"}

    if model_registry is not None:
        info["registry"] = model_registry.get_model_info()

    if ml_engine is not None:
        info["inference"] = ml_engine.get_inference_info()

    return info


@router.get("/regime-history", dependencies=[Depends(verify_api_key)])
async def get_regime_history(request: Request) -> dict[str, Any]:
    """
    Return the regime detector's current state and recent history.
    """
    detector = getattr(request.app.state, "regime_detector", None)
    if detector is None:
        return {"status": "error", "message": "Regime detector not initialised."}

    return detector.get_regime_info()


@router.get("/sentiment-summary", dependencies=[Depends(verify_api_key)])
async def get_sentiment_summary(request: Request) -> dict[str, Any]:
    """
    Return the sentiment pipeline's current state and per-ticker scores.
    """
    sentiment = getattr(request.app.state, "sentiment_pipeline", None)
    if sentiment is None:
        return {"status": "error", "message": "Sentiment pipeline not initialised."}

    return sentiment.get_sentiment_summary()


@router.post("/check-model-updates", dependencies=[Depends(verify_api_key)])
async def check_model_updates(request: Request) -> dict[str, Any]:
    """
    Manually trigger a model update check against the R2 manifest.

    If new versions are found, downloads and loads them.
    """
    ml_engine = getattr(request.app.state, "ml_engine", None)
    if ml_engine is None:
        return {"status": "error", "message": "ML engine not initialised."}

    await ml_engine.initialize()

    return {
        "status": "ok",
        "inference": ml_engine.get_inference_info(),
    }
