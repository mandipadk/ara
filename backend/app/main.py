"""
Ara Backend — FastAPI Application Entry Point.

Bootstraps all services, middleware, and API routers.  Uses the modern
``lifespan`` context manager (not the deprecated ``on_startup`` / ``on_shutdown``
hooks) so resource cleanup is guaranteed even on unclean shutdowns.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.constants import is_market_open
from app.core.logging import setup_logging

# API routers
from app.api.v1 import (
    admin,
    analysis,
    contracts,
    errors,
    health,
    metrics as metrics_router,
    signals,
    stocks,
    trigger,
)

# Middleware
from app.middleware.auth import AuthMiddleware
from app.middleware.error_tracking import ErrorTrackingMiddleware
from app.middleware.timing import TimingMiddleware

# Services
from app.services.analysis import IndicatorEngine
from app.services.contracts import ContractService
from app.services.d1_client import D1Client
from app.services.data_source import DataSourceManager
from app.services.email import EmailService
from app.services.log_sink import SupabaseLogSink
from app.services.metrics import MetricsCollector
from app.services.ml_inference import MLInferenceEngine, ModelRegistry
from app.services.pipeline import PipelineOrchestrator
from app.services.regime import RegimeDetector
from app.services.risk import RiskManager
from app.services.scoring import ScoringEngine
from app.services.sentiment import SentimentPipeline
from app.services.signals import SignalGenerator
from app.services.supabase_client import SupabaseClient
from app.services.watchdog import Watchdog

logger = structlog.get_logger(__name__)


# ── Lifespan ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Application lifespan: initialise services on startup, tear them down
    on shutdown.
    """
    settings = get_settings()

    # 1. Structured logging.
    json_output = settings.ENVIRONMENT == "production"
    setup_logging(json_output=json_output)
    logger.info(
        "app.startup",
        environment=settings.ENVIRONMENT,
        json_logging=json_output,
    )

    # 2. Service construction.
    supabase = SupabaseClient(settings)
    d1_client = D1Client(settings)
    data_source = DataSourceManager(settings)
    email_service = EmailService(settings)
    metrics = MetricsCollector()
    contract_service = ContractService(
        settings=settings,
        d1_client=d1_client,
        email_service=email_service,
    )

    # Phase 5 — ML model registry + inference engine.
    model_registry = ModelRegistry(settings)
    ml_engine = MLInferenceEngine(registry=model_registry)

    # Phase 5 — Market regime detector (rule-based, updated every cycle).
    regime_detector = RegimeDetector()

    # Phase 6 — SEC EDGAR sentiment pipeline (hourly).
    sentiment_pipeline = SentimentPipeline(settings)

    # Phase 7 — Supabase log sink (WARNING+ events persisted to app_logs).
    log_sink = SupabaseLogSink(supabase)

    # Phase 8 — Risk manager (used by analysis API endpoints).
    risk_manager = RiskManager()

    pipeline = PipelineOrchestrator(
        settings=settings,
        data_source=data_source,
        d1_client=d1_client,
        supabase=supabase,
        email_service=email_service,
        contract_service=contract_service,
        regime_detector=regime_detector,
        ml_engine=ml_engine,
        sentiment_pipeline=sentiment_pipeline,
    )

    watchdog = Watchdog(pipeline=pipeline, email_service=email_service)

    # 3. Attach to app state so route handlers can access them.
    app.state.settings = settings
    app.state.supabase = supabase
    app.state.d1_client = d1_client
    app.state.data_source = data_source
    app.state.email_service = email_service
    app.state.metrics = metrics
    app.state.pipeline = pipeline
    app.state.watchdog = watchdog
    app.state.contract_service = contract_service
    app.state.model_registry = model_registry
    app.state.ml_engine = ml_engine
    app.state.regime_detector = regime_detector
    app.state.sentiment_pipeline = sentiment_pipeline
    app.state.log_sink = log_sink
    app.state.risk_manager = risk_manager

    # 4. Initialise async services.
    # ML engine: check R2 for model updates and try to load the latest.
    await ml_engine.initialize()

    # Log sink: start the background flush task.
    await log_sink.start()

    # 5. Record initial bot status.
    supabase.update_bot_status(
        is_running=False,
        environment=settings.ENVIRONMENT,
    )

    # 6. If markets are open, start the polling loop immediately.
    if is_market_open():
        logger.info("app.market_open_starting_pipeline")
        await pipeline.start_polling_loop()
    else:
        logger.info("app.market_closed_awaiting_trigger")

    # 7. Start watchdog.
    await watchdog.start()

    logger.info("app.startup_complete")

    # ── Yield control to the application ──
    yield

    # ── Shutdown ──
    logger.info("app.shutdown_starting")
    await watchdog.stop()
    await pipeline.stop_polling_loop()
    await sentiment_pipeline.close()
    await log_sink.stop()
    await d1_client.close()

    supabase.update_bot_status(is_running=False)
    logger.info("app.shutdown_complete")


# ── App construction ─────────────────────────────────────────────────────────

def create_app() -> FastAPI:
    """Build and return the configured FastAPI application."""
    settings = get_settings()

    application = FastAPI(
        title="Ara Trading Bot",
        description="Algo trading signal bot — API backend",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ── Middleware (applied in reverse order — last added runs first) ────

    # CORS must be outermost so pre-flight OPTIONS get proper headers.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL, "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Auth check (skips /health and /docs).
    application.add_middleware(
        AuthMiddleware,
        api_secret_key=settings.API_SECRET_KEY.get_secret_value(),
    )

    # Request timing & logging.
    application.add_middleware(TimingMiddleware)

    # Unhandled-exception capture.
    application.add_middleware(ErrorTrackingMiddleware)

    # ── Routers ──────────────────────────────────────────────────────────

    application.include_router(health.router)
    application.include_router(trigger.router)
    application.include_router(metrics_router.router)
    application.include_router(signals.router)
    application.include_router(stocks.router)
    application.include_router(errors.router)
    application.include_router(contracts.router)
    application.include_router(analysis.router)
    application.include_router(admin.router)

    # ── Global exception handler ─────────────────────────────────────────

    @application.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        """
        Catch-all for unhandled exceptions that slip past middleware.

        Returns a generic 500 to the client and logs the full traceback.
        """
        logger.error(
            "unhandled_exception_handler",
            path=request.url.path,
            method=request.method,
            error=str(exc),
            exc_info=True,
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    return application


# The ASGI application object that ``uvicorn`` imports.
app = create_app()
