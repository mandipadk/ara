"""
Market data acquisition with automatic failover.

Primary:   Alpaca Markets (free paper-trading account, IEX real-time)
Fallback:  yfinance (free, no API key, but rate-limited)

A circuit-breaker pattern ensures that consecutive Alpaca failures
automatically promote yfinance to primary.  Once 15 minutes have elapsed
the breaker enters HALF_OPEN and retries Alpaca.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import enum
import time
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import structlog
import yfinance as yf
from alpaca.data.historical import StockHistoryClient
from alpaca.data.requests import StockSnapshotRequest
from alpaca.common.exceptions import APIError

from app.core.config import Settings

logger = structlog.get_logger(__name__)


# ─── Circuit Breaker ────────────────────────────────────────────────────────


class BreakerState(enum.Enum):
    CLOSED = "closed"          # primary healthy
    OPEN = "open"              # primary unhealthy, using fallback
    HALF_OPEN = "half_open"    # testing primary again


@dataclass
class CircuitBreaker:
    """
    Simple circuit breaker for the market-data providers.

    * CLOSED  — all requests go to primary.
    * OPEN    — primary failed >= ``threshold`` times; all requests go to fallback.
    * HALF_OPEN — after ``recovery_seconds`` in OPEN, one trial request goes to
      primary.  Success resets to CLOSED; failure goes back to OPEN.
    """

    threshold: int = 3
    recovery_seconds: float = 900.0  # 15 minutes

    state: BreakerState = field(default=BreakerState.CLOSED, init=False)
    consecutive_failures: int = field(default=0, init=False)
    opened_at: float = field(default=0.0, init=False)

    def record_success(self) -> None:
        """Reset the breaker after a successful primary call."""
        if self.state != BreakerState.CLOSED:
            logger.info(
                "circuit_breaker.reset",
                previous_state=self.state.value,
            )
        self.consecutive_failures = 0
        self.state = BreakerState.CLOSED

    def record_failure(self) -> None:
        """Increment failure count; open the breaker when threshold is reached."""
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.threshold:
            self.state = BreakerState.OPEN
            self.opened_at = time.monotonic()
            logger.warning(
                "circuit_breaker.opened",
                failures=self.consecutive_failures,
                recovery_seconds=self.recovery_seconds,
            )

    def should_try_primary(self) -> bool:
        """Return *True* when it is appropriate to route to the primary provider."""
        if self.state == BreakerState.CLOSED:
            return True

        if self.state == BreakerState.OPEN:
            elapsed = time.monotonic() - self.opened_at
            if elapsed >= self.recovery_seconds:
                self.state = BreakerState.HALF_OPEN
                logger.info("circuit_breaker.half_open", elapsed_seconds=round(elapsed, 1))
                return True
            return False

        # HALF_OPEN — let exactly one request through.
        return True


# ─── Provider interfaces ────────────────────────────────────────────────────

_BAR_COLUMNS = ["ticker", "timestamp", "open", "high", "low", "close", "volume", "vwap"]


class AlpacaProvider:
    """
    Fetch latest snapshots from Alpaca Markets via the official Python SDK.
    """

    def __init__(self, settings: Settings) -> None:
        api_key = settings.ALPACA_API_KEY.get_secret_value()
        secret_key = settings.ALPACA_SECRET_KEY.get_secret_value()
        self._client = StockHistoryClient(
            api_key=api_key,
            secret_key=secret_key,
        )

    async def get_snapshots(self, tickers: list[str]) -> pd.DataFrame:
        """
        Fetch the latest bar snapshot for each ticker.

        Alpaca SDK calls are synchronous, so we off-load to the default
        executor to keep the event loop free.
        """
        loop = asyncio.get_running_loop()
        snapshots = await loop.run_in_executor(
            None,
            self._fetch_snapshots,
            tickers,
        )
        return snapshots

    def _fetch_snapshots(self, tickers: list[str]) -> pd.DataFrame:
        """Synchronous helper run inside an executor."""
        request = StockSnapshotRequest(symbol_or_symbols=tickers)
        raw = self._client.get_stock_snapshot(request)

        rows: list[dict] = []
        now_ts = int(dt.datetime.now(tz=dt.timezone.utc).timestamp())
        for symbol, snap in raw.items():
            bar = snap.latest_trade
            daily = snap.daily_bar
            if daily is None:
                continue
            rows.append(
                {
                    "ticker": symbol,
                    "timestamp": now_ts,
                    "open": float(daily.open),
                    "high": float(daily.high),
                    "low": float(daily.low),
                    "close": float(daily.close),
                    "volume": int(daily.volume),
                    "vwap": float(daily.vwap) if daily.vwap else float(bar.price) if bar else 0.0,
                }
            )

        if not rows:
            return pd.DataFrame(columns=_BAR_COLUMNS)
        return pd.DataFrame(rows, columns=_BAR_COLUMNS)


class YFinanceProvider:
    """
    Fallback market data provider via yfinance (no API key required).
    """

    async def get_snapshots(self, tickers: list[str]) -> pd.DataFrame:
        """
        Batch-download the latest 1-day bar for each ticker.

        ``yf.download`` is synchronous + network-bound, so we run it in
        the default executor.
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._download, tickers)

    def _download(self, tickers: list[str]) -> pd.DataFrame:
        """Synchronous yfinance download."""
        # Download 1d bars for the most recent trading day.
        raw = yf.download(
            tickers=tickers,
            period="1d",
            interval="1d",
            group_by="ticker",
            threads=True,
            progress=False,
        )

        rows: list[dict] = []
        now_ts = int(dt.datetime.now(tz=dt.timezone.utc).timestamp())

        if isinstance(raw.columns, pd.MultiIndex):
            # Multiple tickers → MultiIndex columns (ticker, field).
            available_tickers = raw.columns.get_level_values(0).unique()
            for ticker in available_tickers:
                try:
                    sub = raw[ticker].dropna(how="all")
                    if sub.empty:
                        continue
                    last = sub.iloc[-1]
                    rows.append(
                        {
                            "ticker": ticker,
                            "timestamp": now_ts,
                            "open": float(last.get("Open", 0)),
                            "high": float(last.get("High", 0)),
                            "low": float(last.get("Low", 0)),
                            "close": float(last.get("Close", 0)),
                            "volume": int(last.get("Volume", 0)),
                            "vwap": float(last.get("Close", 0)),  # yf has no native VWAP
                        }
                    )
                except Exception:
                    continue
        else:
            # Single ticker or flat columns.
            if not raw.empty:
                last = raw.iloc[-1]
                ticker = tickers[0] if len(tickers) == 1 else "UNKNOWN"
                rows.append(
                    {
                        "ticker": ticker,
                        "timestamp": now_ts,
                        "open": float(last.get("Open", 0)),
                        "high": float(last.get("High", 0)),
                        "low": float(last.get("Low", 0)),
                        "close": float(last.get("Close", 0)),
                        "volume": int(last.get("Volume", 0)),
                        "vwap": float(last.get("Close", 0)),
                    }
                )

        if not rows:
            return pd.DataFrame(columns=_BAR_COLUMNS)
        return pd.DataFrame(rows, columns=_BAR_COLUMNS)


# ─── Orchestrator ────────────────────────────────────────────────────────────


class DataSourceManager:
    """
    Orchestrates Alpaca + yfinance with circuit-breaker failover.

    Usage::

        mgr = DataSourceManager(settings)
        df = await mgr.fetch(tickers)
    """

    def __init__(self, settings: Settings) -> None:
        self._alpaca = AlpacaProvider(settings)
        self._yfinance = YFinanceProvider()
        self._breaker = CircuitBreaker(threshold=3, recovery_seconds=900.0)
        self._active_provider: str = "alpaca"

    @property
    def active_provider(self) -> str:
        return self._active_provider

    @property
    def breaker_state(self) -> str:
        return self._breaker.state.value

    async def fetch(self, tickers: list[str]) -> pd.DataFrame:
        """
        Fetch latest bar data for *tickers*, automatically failing over
        between Alpaca and yfinance.

        Returns a DataFrame with columns:
        ``ticker, timestamp, open, high, low, close, volume, vwap``.
        """
        if self._breaker.should_try_primary():
            try:
                df = await self._alpaca.get_snapshots(tickers)
                if df.empty:
                    raise ValueError("Alpaca returned empty DataFrame")
                self._breaker.record_success()
                self._active_provider = "alpaca"
                logger.info(
                    "data_source.fetch_ok",
                    provider="alpaca",
                    tickers_returned=len(df),
                )
                return df
            except Exception as exc:
                self._breaker.record_failure()
                logger.warning(
                    "data_source.alpaca_failed",
                    error=str(exc),
                    breaker_state=self._breaker.state.value,
                )

        # Fallback to yfinance.
        try:
            df = await self._yfinance.get_snapshots(tickers)
            self._active_provider = "yfinance"
            logger.info(
                "data_source.fetch_ok",
                provider="yfinance",
                tickers_returned=len(df),
            )
            return df
        except Exception as exc:
            logger.error("data_source.all_providers_failed", error=str(exc))
            return pd.DataFrame(columns=_BAR_COLUMNS)
