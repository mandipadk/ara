"""
Main pipeline orchestrator — the heartbeat of the Ara trading bot.

Every 5 minutes (configurable) the orchestrator executes one *cycle*:

1. Fetch latest market data (Alpaca or yfinance via circuit breaker)
2. Write raw bars to Cloudflare D1
3. Compute technical indicators (pandas-ta, run in thread pool)
4. Compute composite scores (cross-sectional z-scores, regime-weighted)
5. Generate trade signals (deduped, capped, with factor explanations)
6. Push snapshots + signals + status to Supabase
7. Send email alerts for actionable signals

The polling loop runs as an ``asyncio.Task`` and is resilient: any single-
cycle failure is caught, logged, recorded in Supabase error tracking, and
the loop continues.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time
import traceback
from typing import Any

import pandas as pd
import structlog

from app.core.config import Settings
from app.core.constants import SP500_TICKERS, get_sector, is_market_open
from app.services.analysis import IndicatorEngine
from app.services.contracts import ContractService
from app.services.d1_client import D1Client
from app.services.data_source import DataSourceManager
from app.services.email import EmailService
from app.services.metrics import MetricsCollector
from app.services.ml_inference import MLInferenceEngine
from app.services.regime import RegimeDetector
from app.services.scoring import ScoringEngine
from app.services.sentiment import SentimentPipeline
from app.services.signals import SignalGenerator
from app.services.supabase_client import SupabaseClient

logger = structlog.get_logger(__name__)

# We fetch tickers in batches to keep per-request payload size manageable.
_TICKER_BATCH_SIZE = 100


class PipelineOrchestrator:
    """
    Coordinates the entire data-fetch → analysis → signal pipeline.

    Instantiated once at application startup and held in ``app.state``.
    """

    def __init__(
        self,
        settings: Settings,
        data_source: DataSourceManager,
        d1_client: D1Client,
        supabase: SupabaseClient,
        email_service: EmailService,
        contract_service: ContractService | None = None,
        regime_detector: RegimeDetector | None = None,
        ml_engine: MLInferenceEngine | None = None,
        sentiment_pipeline: SentimentPipeline | None = None,
    ) -> None:
        self._settings = settings
        self._data_source = data_source
        self._d1 = d1_client
        self._supabase = supabase
        self._email = email_service
        self._contracts = contract_service
        self._metrics = MetricsCollector()

        # Phase 5 — external services (optional for backwards compat).
        self._regime_detector = regime_detector
        self._ml_engine = ml_engine
        self._sentiment_pipeline = sentiment_pipeline

        # Analysis engines — initialised once, reused across cycles.
        self._indicator_engine = IndicatorEngine()
        self._scoring_engine = ScoringEngine(regime="unknown")
        self._signal_generator = SignalGenerator()

        # Contract fetch tracking — run once per hour, not every 5-min cycle.
        self._last_contract_fetch: float = 0.0
        self._CONTRACT_FETCH_INTERVAL = 3600.0  # 1 hour

        # Sentiment tracking — run once per hour, not every 5-min cycle.
        self._last_sentiment_run: float = 0.0
        self._SENTIMENT_INTERVAL = 3600.0  # 1 hour

        # ML model check tracking — refresh from R2 every 6 hours.
        self._last_model_check: float = 0.0
        self._MODEL_CHECK_INTERVAL = 21600.0  # 6 hours

        # Data retention cleanup — run once per day during off-market hours.
        self._last_cleanup: float = 0.0
        self._CLEANUP_INTERVAL = 86400.0  # 24 hours

        # Last DataFrames — retained for API endpoints (risk analysis, distribution).
        self.last_scored_df: pd.DataFrame | None = None
        self.last_indicators_df: pd.DataFrame | None = None

        # Runtime state
        self._polling_task: asyncio.Task[None] | None = None
        self._is_running: bool = False
        self.last_poll_at: str = ""
        self.last_poll_duration_ms: float = 0.0

    # ── Public interface ─────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """Whether the background polling loop is currently active."""
        return self._is_running and self._polling_task is not None and not self._polling_task.done()

    async def start_polling_loop(self) -> None:
        """
        Launch the infinite polling loop as a background task.

        Safe to call multiple times — a second call is a no-op if the loop
        is already running.
        """
        if self.is_running:
            logger.info("pipeline.already_running")
            return

        self._is_running = True
        self._polling_task = asyncio.create_task(self._loop(), name="pipeline-poll-loop")
        logger.info("pipeline.polling_loop_started", interval=self._settings.POLL_INTERVAL_SECONDS)

    async def stop_polling_loop(self) -> None:
        """Cancel the background polling loop gracefully."""
        self._is_running = False
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()
            try:
                await self._polling_task
            except asyncio.CancelledError:
                pass
        self._polling_task = None
        logger.info("pipeline.polling_loop_stopped")

    # ── One cycle ────────────────────────────────────────────────────────

    @property
    def scoring_engine(self) -> ScoringEngine:
        """Expose the scoring engine for API endpoints (e.g. regime info)."""
        return self._scoring_engine

    async def run_cycle(self) -> dict[str, Any]:
        """
        Execute one full pipeline iteration.

        Returns a summary dict for logging and the trigger endpoint.

        Steps:
        1. Fetch market data (Alpaca / yfinance)
        2. Write bars to D1
        3. Compute technical indicators (pandas-ta in thread pool)
        3b. Inject contract z-scores (hourly fetch from USASpending.gov)
        3c. Run sentiment analysis (hourly fetch from SEC EDGAR)
        3d. Detect market regime (updates scoring engine weights)
        3e. Run ML inference (ONNX, inject ml_z)
        4. Compute composite scores (cross-sectional z-scores)
        5. Generate trade signals (deduped, capped at 20)
        6. Push to Supabase + D1 + email alerts
        """
        cycle_start = time.monotonic()
        summary: dict[str, Any] = {
            "tickers_fetched": 0,
            "bars_written": 0,
            "indicators_computed": 0,
            "signals_generated": 0,
            "regime": self._scoring_engine.regime,
            "ml_available": False,
            "sentiment_tickers": 0,
            "errors": [],
        }

        try:
            # 1. Fetch market data in batches.
            all_bars = pd.DataFrame()
            for batch_start in range(0, len(SP500_TICKERS), _TICKER_BATCH_SIZE):
                batch = SP500_TICKERS[batch_start : batch_start + _TICKER_BATCH_SIZE]
                df = await self._data_source.fetch(batch)
                if not df.empty:
                    all_bars = pd.concat([all_bars, df], ignore_index=True)

            summary["tickers_fetched"] = len(all_bars)
            logger.info("pipeline.data_fetched", tickers=len(all_bars))

            # 2. Write bars to D1.
            if not all_bars.empty:
                bars_written = await self._d1.batch_insert_bars(all_bars)
                summary["bars_written"] = bars_written

            # 3. Compute technical indicators.
            # Fetches historical bars from D1 per ticker, computes pandas-ta
            # indicators in thread pool, returns one row per ticker.
            indicators_df = pd.DataFrame()
            if not all_bars.empty:
                indicators_df = await self._indicator_engine.compute(
                    all_bars, self._d1
                )
                summary["indicators_computed"] = len(indicators_df)
                logger.info(
                    "pipeline.indicators_computed",
                    count=len(indicators_df),
                )

            # 3b. Inject contract z-scores if the contract service is active.
            # Contract data is fetched hourly (not every 5-min cycle) to
            # respect USASpending.gov rate limits.
            if (
                self._contracts is not None
                and not indicators_df.empty
                and time.monotonic() - self._last_contract_fetch > self._CONTRACT_FETCH_INTERVAL
            ):
                try:
                    await self._contracts.run_daily_fetch(lookback_days=1)
                    self._last_contract_fetch = time.monotonic()
                    logger.info("pipeline.contract_fetch_complete")
                except Exception as exc:
                    logger.error("pipeline.contract_fetch_error", error=str(exc))

            if self._contracts is not None and not indicators_df.empty:
                try:
                    tickers = indicators_df["ticker"].tolist()
                    contract_z = await self._contracts.get_contract_z_scores(
                        tickers
                    )
                    # Merge contract_z into indicators so the scoring engine
                    # can pick it up as a pre-computed column.
                    indicators_df["contract_z"] = indicators_df["ticker"].map(
                        contract_z
                    ).fillna(0.0)
                except Exception as exc:
                    logger.error("pipeline.contract_z_error", error=str(exc))

            # 3c. Run sentiment analysis (hourly).
            # Fetches 8-K filings from SEC EDGAR, scores via keyword lexicon
            # (or TinyFinBERT if available), and produces per-ticker z-scores.
            # Sentiment z-scores are stored for API/display; they feed into
            # ML model features once models are trained.
            if (
                self._sentiment_pipeline is not None
                and not indicators_df.empty
                and time.monotonic() - self._last_sentiment_run > self._SENTIMENT_INTERVAL
            ):
                try:
                    tickers = indicators_df["ticker"].tolist()
                    sentiment_z = await self._sentiment_pipeline.run(tickers)
                    summary["sentiment_tickers"] = len(sentiment_z)

                    # Inject sentiment_z into indicators_df for storage
                    # in snapshots.  The scoring engine does not yet weight
                    # this factor — it will flow through ml_z once models
                    # include sentiment features.
                    if sentiment_z:
                        indicators_df["sentiment_z"] = indicators_df["ticker"].map(
                            sentiment_z
                        ).fillna(0.0)

                    self._last_sentiment_run = time.monotonic()
                    logger.info(
                        "pipeline.sentiment_complete",
                        tickers_scored=len(sentiment_z),
                    )
                except Exception as exc:
                    logger.error("pipeline.sentiment_error", error=str(exc))

            # 3d. Detect market regime and update scoring engine weights.
            # The regime detector analyses market-wide indicators (EMA
            # crossovers, ADX, breadth) and returns bull/bear/sideways.
            if self._regime_detector is not None and not indicators_df.empty:
                try:
                    new_regime = await asyncio.to_thread(
                        self._regime_detector.detect, indicators_df
                    )
                    if new_regime != self._scoring_engine.regime:
                        logger.info(
                            "pipeline.regime_changed",
                            old=self._scoring_engine.regime,
                            new=new_regime,
                            confidence=round(self._regime_detector.confidence, 3),
                        )
                    self._scoring_engine.set_regime(new_regime)
                    summary["regime"] = new_regime
                except Exception as exc:
                    logger.error("pipeline.regime_detection_error", error=str(exc))

            # 3e. Run ML inference to produce ml_z predictions.
            # Graceful degradation: if ONNX models are unavailable, returns
            # {ticker: 0.0} — the ml_z factor contributes nothing.
            if self._ml_engine is not None and not indicators_df.empty:
                try:
                    # Periodically check R2 for model updates.
                    if time.monotonic() - self._last_model_check > self._MODEL_CHECK_INTERVAL:
                        await self._ml_engine.initialize()
                        self._last_model_check = time.monotonic()

                    ml_predictions = await asyncio.to_thread(
                        self._ml_engine.predict, indicators_df
                    )
                    summary["ml_available"] = self._ml_engine.available

                    if ml_predictions:
                        indicators_df["ml_z"] = indicators_df["ticker"].map(
                            ml_predictions
                        ).fillna(0.0)
                        logger.info(
                            "pipeline.ml_inference_complete",
                            available=self._ml_engine.available,
                            tickers=len(ml_predictions),
                        )
                except Exception as exc:
                    logger.error("pipeline.ml_inference_error", error=str(exc))

            # Retain indicators for API endpoints (risk analysis, etc.).
            self.last_indicators_df = indicators_df if not indicators_df.empty else None

            # 4. Compute composite scores (cross-sectional z-scores).
            scores_df = pd.DataFrame()
            if not indicators_df.empty:
                scores_df = await asyncio.to_thread(
                    self._scoring_engine.score, indicators_df
                )

            # Retain scored DataFrame for API endpoints.
            self.last_scored_df = scores_df if not scores_df.empty else None

            # 5. Generate trade signals (deduped, capped at 20).
            signals: list[dict[str, Any]] = []
            if not scores_df.empty:
                signals = self._signal_generator.generate(
                    scores_df,
                    regime=self._scoring_engine.regime,
                )
            summary["signals_generated"] = len(signals)

            # 6. Push to Supabase.
            # 6a. Analysis snapshots — enriched with scores and indicators.
            if not scores_df.empty:
                snapshots = self._build_snapshots(scores_df)
                self._supabase.upsert_analysis_snapshots(snapshots)
            elif not all_bars.empty:
                # Fallback: minimal snapshots from raw bars if scoring failed.
                snapshots = self._build_minimal_snapshots(all_bars)
                self._supabase.upsert_analysis_snapshots(snapshots)

            # 6b. Signals.
            if signals:
                self._supabase.insert_signals(signals)
                for sig in signals:
                    self._metrics.record_signal()

            # 6c. Write analysis results to D1 for historical querying.
            if not scores_df.empty:
                await self._write_analysis_to_d1(scores_df)

            # 6d. Bot status heartbeat.
            duration_ms = (time.monotonic() - cycle_start) * 1000
            self.last_poll_at = dt.datetime.now(tz=dt.timezone.utc).isoformat()
            self.last_poll_duration_ms = duration_ms

            self._supabase.update_bot_status(
                is_running=True,
                last_poll_at=self.last_poll_at,
                last_poll_duration_ms=round(duration_ms, 2),
                active_provider=self._data_source.active_provider,
                breaker_state=self._data_source.breaker_state,
                tickers_tracked=len(all_bars),
                signals_today=self._metrics.signals_today,
                errors_today=self._metrics.errors_today,
                market_regime=self._scoring_engine.regime,
            )

            self._metrics.record_poll(duration_ms, self._data_source.active_provider)

            # 7. Email alerts for actionable signals.
            for sig in signals:
                self._email.send_signal_alert(sig)

            logger.info(
                "pipeline.cycle_complete",
                duration_ms=round(duration_ms, 2),
                tickers=summary["tickers_fetched"],
                bars=summary["bars_written"],
                indicators=summary["indicators_computed"],
                signals=summary["signals_generated"],
                regime=summary["regime"],
                ml_available=summary["ml_available"],
            )

        except Exception as exc:
            self._handle_cycle_error(exc, summary)

        return summary

    # ── Private helpers ──────────────────────────────────────────────────

    async def _loop(self) -> None:
        """
        Infinite loop that calls ``run_cycle()`` then sleeps.

        Only runs during market hours to conserve Render free-tier resources
        (the cron trigger will wake us up when markets open).
        """
        while self._is_running:
            try:
                if is_market_open():
                    await self.run_cycle()
                else:
                    logger.debug("pipeline.market_closed_skipping")
                    # Still update bot status so the dashboard shows "market closed".
                    self._supabase.update_bot_status(
                        is_running=True,
                        market_open=False,
                        last_poll_at=dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                    )
                # Daily data retention cleanup (runs once per day, off-market hours).
                if (
                    not is_market_open()
                    and time.monotonic() - self._last_cleanup > self._CLEANUP_INTERVAL
                ):
                    try:
                        self._supabase.cleanup_old_data()
                        self._last_cleanup = time.monotonic()
                        logger.info("pipeline.cleanup_complete")
                    except Exception as exc:
                        logger.error("pipeline.cleanup_error", error=str(exc))

            except asyncio.CancelledError:
                logger.info("pipeline.loop_cancelled")
                raise
            except Exception as exc:
                logger.error("pipeline.loop_unexpected_error", error=str(exc))
                self._metrics.record_error()

            await asyncio.sleep(self._settings.POLL_INTERVAL_SECONDS)

    def _build_snapshots(self, scores_df: pd.DataFrame) -> list[dict[str, Any]]:
        """
        Build analysis snapshot dicts from scored data.

        These are upserted into Supabase ``analysis_snapshots`` and pushed
        to the dashboard via Realtime.
        """
        snapshots: list[dict[str, Any]] = []
        now_iso = dt.datetime.now(tz=dt.timezone.utc).isoformat()

        for _, row in scores_df.iterrows():
            ticker = row["ticker"]
            snapshots.append(
                {
                    "ticker": ticker,
                    "sector": str(row.get("sector", get_sector(ticker))),
                    "composite_score": round(float(row.get("composite_score", 0)), 4),
                    "confidence": round(float(row.get("confidence", 0)), 4),
                    "signal": str(row.get("signal", "hold")),
                    "trend_z": round(float(row.get("trend_z", 0)), 4),
                    "momentum_z": round(float(row.get("momentum_z", 0)), 4),
                    "volume_z": round(float(row.get("volume_z", 0)), 4),
                    "volatility_z": round(float(row.get("volatility_z", 0)), 4),
                    "contract_z": round(float(row.get("contract_z", 0)), 4),
                    "ml_z": round(float(row.get("ml_z", 0)), 4),
                    "price": round(float(row.get("close_price", 0)), 2),
                    "change_pct": 0.0,  # Needs prior close — deferred.
                    "updated_at": now_iso,
                }
            )
        return snapshots

    def _build_minimal_snapshots(self, bars: pd.DataFrame) -> list[dict[str, Any]]:
        """
        Fallback: build snapshots from raw bars when scoring is unavailable.
        """
        snapshots: list[dict[str, Any]] = []
        now_iso = dt.datetime.now(tz=dt.timezone.utc).isoformat()

        for _, row in bars.iterrows():
            ticker = row["ticker"]
            snapshots.append(
                {
                    "ticker": ticker,
                    "sector": get_sector(ticker),
                    "composite_score": 0.0,
                    "confidence": 0.0,
                    "signal": "hold",
                    "price": round(float(row.get("close", 0)), 2),
                    "updated_at": now_iso,
                }
            )
        return snapshots

    async def _write_analysis_to_d1(self, scores_df: pd.DataFrame) -> None:
        """
        Persist analysis results to D1 for historical querying.
        """
        try:
            now_ts = int(dt.datetime.now(tz=dt.timezone.utc).timestamp())
            analysis_df = scores_df[["ticker", "composite_score"]].copy()
            analysis_df["timestamp"] = now_ts
            await self._d1.batch_insert_analysis(analysis_df)
        except Exception as exc:
            logger.error("pipeline.d1_analysis_write_error", error=str(exc))

    def _handle_cycle_error(
        self,
        exc: Exception,
        summary: dict[str, Any],
    ) -> None:
        """Log, record, and survive a cycle error."""
        tb = traceback.format_exc()
        logger.error("pipeline.cycle_error", error=str(exc), traceback=tb[:1000])
        self._metrics.record_error()
        summary["errors"].append(str(exc))

        # Record in Supabase error tracking.
        try:
            import hashlib

            fingerprint = hashlib.sha256(
                f"PipelineOrchestrator.run_cycle:{type(exc).__name__}".encode()
            ).hexdigest()
            group_id = self._supabase.insert_error_group(
                fingerprint=fingerprint,
                error_type=type(exc).__name__,
                message=str(exc),
                severity="error",
            )
            if group_id is not None:
                self._supabase.insert_error_event(
                    group_id=group_id,
                    traceback=tb,
                    context={"summary": summary},
                )
        except Exception:
            # Error tracking itself failed — just log and move on.
            logger.error("pipeline.error_tracking_failed")
