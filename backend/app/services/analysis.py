"""
Technical analysis engine for the Ara trading bot.

Computes technical indicators on historical bar data using pandas-ta.  Because
each pipeline poll delivers only the *latest* snapshot bar per ticker (a single
row from a 5-min cycle), this module first fetches enough historical bars from
Cloudflare D1 to satisfy the longest lookback window (200 bars for EMA-200),
computes all indicators on the full history, and returns only the most recent
values.

Indicators
----------
* **Trend** — EMA 9 / 21 / 50 / 200, ADX (14)
* **Momentum** — RSI (14), MACD (12, 26, 9) with signal & histogram
* **Volume** — OBV, MFI (14)
* **Volatility** — Bollinger Bands (20, 2) with width, ATR (14),
  Keltner Channels (20, 1.5)
* **Support / Resistance** — Traditional Pivot Points (pivot, R1, S1)

All pandas-ta work is offloaded to a thread via ``asyncio.to_thread()`` so the
event loop is never blocked by numerical computation.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import math
import time
from typing import Any

import numpy as np
import pandas as pd
import pandas_ta as ta
import structlog

from app.services.d1_client import D1Client

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Longest lookback any indicator needs (EMA-200 requires >= 200 bars).
_MAX_LOOKBACK_BARS = 200

# How far back (in seconds) we query D1 to ensure we have enough bars.
# 200 bars * 5 min/bar = 1 000 min.  We add generous padding for gaps /
# weekends / holidays, so we request ~30 days of history.
_HISTORY_WINDOW_SECONDS = 30 * 24 * 60 * 60  # 30 days

# Process tickers in parallel batches to avoid overwhelming D1.
_TICKER_BATCH_SIZE = 25

# Output columns in the returned DataFrame (order matters for readability).
OUTPUT_COLUMNS: list[str] = [
    "ticker",
    "close_price",
    "volume",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_200",
    "adx",
    "rsi",
    "macd",
    "macd_signal",
    "macd_hist",
    "obv",
    "mfi",
    "bb_upper",
    "bb_lower",
    "bb_width",
    "atr",
    "kc_upper",
    "kc_lower",
    "pivot",
    "r1",
    "s1",
]


# ---------------------------------------------------------------------------
# Indicator Engine
# ---------------------------------------------------------------------------


class IndicatorEngine:
    """
    Compute technical indicators for a set of tickers.

    The engine is stateless — all configuration lives in module-level constants.
    Instantiate once and call :meth:`compute` on every pipeline cycle.

    Example::

        engine = IndicatorEngine()
        results = await engine.compute(latest_bars, d1_client)
    """

    # ── Public API ──────────────────────────────────────────────────────────

    async def compute(
        self,
        bars: pd.DataFrame,
        d1_client: D1Client,
    ) -> pd.DataFrame:
        """
        Compute technical indicators for every ticker in *bars*.

        Parameters
        ----------
        bars:
            Latest snapshot bars — one row per ticker.  Expected columns:
            ``ticker, timestamp, open, high, low, close, volume, vwap``.
        d1_client:
            Async D1 client used to fetch historical bars.

        Returns
        -------
        pd.DataFrame
            One row per ticker with columns defined in :data:`OUTPUT_COLUMNS`.
            Indicators that could not be computed (insufficient history) are
            set to ``NaN``.
        """
        if bars.empty:
            logger.warning("analysis.compute_skipped", reason="empty_input")
            return pd.DataFrame(columns=OUTPUT_COLUMNS)

        tickers: list[str] = bars["ticker"].unique().tolist()
        cycle_start = time.monotonic()
        logger.info("analysis.compute_start", ticker_count=len(tickers))

        # Fetch historical bars for all tickers in parallel batches.
        history_map = await self._fetch_histories(tickers, d1_client)

        # Merge the latest snapshot row into each ticker's history so we
        # always include the freshest data even if D1 hasn't ingested it yet.
        history_map = self._merge_latest(history_map, bars)

        # Compute indicators per ticker — offload to a thread pool.
        results: list[dict[str, Any]] = await self._compute_all(
            tickers, history_map
        )

        elapsed_ms = (time.monotonic() - cycle_start) * 1000
        logger.info(
            "analysis.compute_done",
            ticker_count=len(tickers),
            results_count=len(results),
            elapsed_ms=round(elapsed_ms, 2),
        )

        if not results:
            return pd.DataFrame(columns=OUTPUT_COLUMNS)

        df = pd.DataFrame(results, columns=OUTPUT_COLUMNS)
        return df

    # ── History fetching ────────────────────────────────────────────────────

    async def _fetch_histories(
        self,
        tickers: list[str],
        d1_client: D1Client,
    ) -> dict[str, pd.DataFrame]:
        """
        Fetch recent historical bars from D1 for each ticker.

        Tickers are processed in parallel batches of ``_TICKER_BATCH_SIZE``.
        Returns a mapping of ``ticker -> DataFrame`` sorted by timestamp ASC.
        """
        now_ts = int(dt.datetime.now(tz=dt.timezone.utc).timestamp())
        start_ts = now_ts - _HISTORY_WINDOW_SECONDS

        history_map: dict[str, pd.DataFrame] = {}

        for batch_start in range(0, len(tickers), _TICKER_BATCH_SIZE):
            batch = tickers[batch_start : batch_start + _TICKER_BATCH_SIZE]
            tasks = [
                self._fetch_one(ticker, start_ts, now_ts, d1_client)
                for ticker in batch
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for ticker, result in zip(batch, results):
                if isinstance(result, BaseException):
                    logger.error(
                        "analysis.history_fetch_error",
                        ticker=ticker,
                        error=str(result),
                    )
                    history_map[ticker] = pd.DataFrame()
                else:
                    history_map[ticker] = result

        logger.debug(
            "analysis.histories_fetched",
            total=len(history_map),
            non_empty=sum(1 for df in history_map.values() if not df.empty),
        )
        return history_map

    @staticmethod
    async def _fetch_one(
        ticker: str,
        start_ts: int,
        end_ts: int,
        d1_client: D1Client,
    ) -> pd.DataFrame:
        """Fetch bars for a single ticker from D1 and return as a DataFrame."""
        rows = await d1_client.query_bars(ticker, start_ts, end_ts)
        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows)

        # Normalise column names — D1 stores ``timestamp`` as ``ts`` or
        # ``timestamp`` depending on the query.  Accept both.
        rename_map: dict[str, str] = {}
        if "ts" in df.columns and "timestamp" not in df.columns:
            rename_map["ts"] = "timestamp"
        if rename_map:
            df = df.rename(columns=rename_map)

        # Ensure numeric types for OHLCV.
        numeric_cols = ["open", "high", "low", "close", "volume", "vwap"]
        for col in numeric_cols:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_numeric(df["timestamp"], errors="coerce")
            df = df.sort_values("timestamp").reset_index(drop=True)

        return df

    # ── Merge latest snapshot ──────────────────────────────────────────────

    @staticmethod
    def _merge_latest(
        history_map: dict[str, pd.DataFrame],
        latest_bars: pd.DataFrame,
    ) -> dict[str, pd.DataFrame]:
        """
        Append the latest snapshot bar to each ticker's history.

        If the snapshot timestamp already exists in the history it is skipped
        to avoid duplicates.
        """
        for _, row in latest_bars.iterrows():
            ticker = row["ticker"]
            hist = history_map.get(ticker, pd.DataFrame())

            ts = row.get("timestamp")
            if not hist.empty and "timestamp" in hist.columns and ts is not None:
                if int(ts) in hist["timestamp"].values:
                    continue  # already present

            new_row = pd.DataFrame([row.to_dict()])
            if hist.empty:
                history_map[ticker] = new_row
            else:
                history_map[ticker] = pd.concat(
                    [hist, new_row], ignore_index=True
                )

        return history_map

    # ── Parallel indicator computation ─────────────────────────────────────

    async def _compute_all(
        self,
        tickers: list[str],
        history_map: dict[str, pd.DataFrame],
    ) -> list[dict[str, Any]]:
        """
        Compute indicators for every ticker, running the CPU-bound pandas-ta
        work in thread-pool batches.
        """
        results: list[dict[str, Any]] = []

        for batch_start in range(0, len(tickers), _TICKER_BATCH_SIZE):
            batch = tickers[batch_start : batch_start + _TICKER_BATCH_SIZE]
            tasks = [
                asyncio.to_thread(
                    _compute_indicators_for_ticker,
                    ticker,
                    history_map.get(ticker, pd.DataFrame()),
                )
                for ticker in batch
            ]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            for ticker, result in zip(batch, batch_results):
                if isinstance(result, BaseException):
                    logger.error(
                        "analysis.indicator_error",
                        ticker=ticker,
                        error=str(result),
                    )
                    # Return a row with NaN for all indicator columns.
                    results.append(_empty_row(ticker))
                elif result is not None:
                    results.append(result)

        return results


# ---------------------------------------------------------------------------
# Pure-function indicator computation (runs inside a thread)
# ---------------------------------------------------------------------------


def _compute_indicators_for_ticker(
    ticker: str,
    df: pd.DataFrame,
) -> dict[str, Any] | None:
    """
    Compute all technical indicators for one ticker on its historical
    DataFrame.  Returns a flat dict with the latest values, or *None* if
    there is no data at all.

    This function is **synchronous** and designed to run via
    ``asyncio.to_thread()``.
    """
    if df.empty:
        logger.warning("analysis.no_history", ticker=ticker)
        return _empty_row(ticker)

    # Ensure we have the minimum columns.
    required = {"open", "high", "low", "close", "volume"}
    if not required.issubset(df.columns):
        logger.warning(
            "analysis.missing_columns",
            ticker=ticker,
            columns=list(df.columns),
        )
        return _empty_row(ticker)

    # Work on a copy so we don't mutate the caller's data.
    df = df.copy()

    # Grab the latest close / volume before indicator computation.
    latest_close = _safe_float(df["close"].iloc[-1])
    latest_volume = _safe_float(df["volume"].iloc[-1])

    row: dict[str, Any] = {
        "ticker": ticker,
        "close_price": latest_close,
        "volume": latest_volume,
    }

    # ── Trend indicators ────────────────────────────────────────────────
    row["ema_9"] = _last_value(ta.ema(df["close"], length=9))
    row["ema_21"] = _last_value(ta.ema(df["close"], length=21))
    row["ema_50"] = _last_value(ta.ema(df["close"], length=50))
    row["ema_200"] = _last_value(ta.ema(df["close"], length=200))

    adx_df = ta.adx(df["high"], df["low"], df["close"], length=14)
    if adx_df is not None and not adx_df.empty:
        # pandas-ta returns columns like ADX_14, DMP_14, DMN_14.
        adx_col = [c for c in adx_df.columns if c.startswith("ADX")]
        row["adx"] = _safe_float(adx_df[adx_col[0]].iloc[-1]) if adx_col else float("nan")
    else:
        row["adx"] = float("nan")

    # ── Momentum indicators ─────────────────────────────────────────────
    row["rsi"] = _last_value(ta.rsi(df["close"], length=14))

    macd_df = ta.macd(df["close"], fast=12, slow=26, signal=9)
    if macd_df is not None and not macd_df.empty:
        macd_cols = macd_df.columns.tolist()
        # Typical columns: MACD_12_26_9, MACDs_12_26_9, MACDh_12_26_9
        row["macd"] = _safe_float(macd_df[macd_cols[0]].iloc[-1]) if len(macd_cols) > 0 else float("nan")
        row["macd_signal"] = _safe_float(macd_df[macd_cols[1]].iloc[-1]) if len(macd_cols) > 1 else float("nan")
        row["macd_hist"] = _safe_float(macd_df[macd_cols[2]].iloc[-1]) if len(macd_cols) > 2 else float("nan")
    else:
        row["macd"] = float("nan")
        row["macd_signal"] = float("nan")
        row["macd_hist"] = float("nan")

    # ── Volume indicators ───────────────────────────────────────────────
    row["obv"] = _last_value(ta.obv(df["close"], df["volume"]))
    row["mfi"] = _last_value(
        ta.mfi(df["high"], df["low"], df["close"], df["volume"], length=14)
    )

    # ── Volatility indicators ───────────────────────────────────────────
    bb_df = ta.bbands(df["close"], length=20, std=2)
    if bb_df is not None and not bb_df.empty:
        bb_cols = bb_df.columns.tolist()
        # Typical: BBL_20_2.0, BBM_20_2.0, BBU_20_2.0, BBB_20_2.0, BBP_20_2.0
        bbl = [c for c in bb_cols if c.startswith("BBL")]
        bbu = [c for c in bb_cols if c.startswith("BBU")]
        bbb = [c for c in bb_cols if c.startswith("BBB")]
        row["bb_lower"] = _safe_float(bb_df[bbl[0]].iloc[-1]) if bbl else float("nan")
        row["bb_upper"] = _safe_float(bb_df[bbu[0]].iloc[-1]) if bbu else float("nan")
        row["bb_width"] = _safe_float(bb_df[bbb[0]].iloc[-1]) if bbb else float("nan")
    else:
        row["bb_upper"] = float("nan")
        row["bb_lower"] = float("nan")
        row["bb_width"] = float("nan")

    row["atr"] = _last_value(
        ta.atr(df["high"], df["low"], df["close"], length=14)
    )

    kc_df = ta.kc(
        df["high"],
        df["low"],
        df["close"],
        length=20,
        scalar=1.5,
    )
    if kc_df is not None and not kc_df.empty:
        kc_cols = kc_df.columns.tolist()
        kcl = [c for c in kc_cols if c.startswith("KCL") or c.startswith("KCl")]
        kcu = [c for c in kc_cols if c.startswith("KCU") or c.startswith("KCu")]
        row["kc_lower"] = _safe_float(kc_df[kcl[0]].iloc[-1]) if kcl else float("nan")
        row["kc_upper"] = _safe_float(kc_df[kcu[0]].iloc[-1]) if kcu else float("nan")
    else:
        row["kc_upper"] = float("nan")
        row["kc_lower"] = float("nan")

    # ── Support / Resistance — Traditional Pivot Points ─────────────────
    # Pivot points use the *previous* period's H, L, C.  We take the
    # second-to-last row if available, otherwise the last row.
    if len(df) >= 2:
        prev = df.iloc[-2]
    else:
        prev = df.iloc[-1]

    prev_high = _safe_float(prev["high"])
    prev_low = _safe_float(prev["low"])
    prev_close = _safe_float(prev["close"])

    if not (math.isnan(prev_high) or math.isnan(prev_low) or math.isnan(prev_close)):
        pivot = (prev_high + prev_low + prev_close) / 3.0
        r1 = 2.0 * pivot - prev_low
        s1 = 2.0 * pivot - prev_high
        row["pivot"] = round(pivot, 4)
        row["r1"] = round(r1, 4)
        row["s1"] = round(s1, 4)
    else:
        row["pivot"] = float("nan")
        row["r1"] = float("nan")
        row["s1"] = float("nan")

    return row


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _last_value(series: pd.Series | None) -> float:
    """
    Extract the last non-NaN value from a pandas Series.

    Returns ``NaN`` if the series is *None*, empty, or all-NaN.
    """
    if series is None or series.empty:
        return float("nan")
    val = series.iloc[-1]
    return _safe_float(val)


def _safe_float(val: Any) -> float:
    """
    Coerce *val* to a Python float, returning ``NaN`` on failure.

    Handles numpy scalars, ``None``, and non-numeric strings gracefully.
    """
    if val is None:
        return float("nan")
    try:
        f = float(val)
        return f if not math.isnan(f) and not math.isinf(f) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def _empty_row(ticker: str) -> dict[str, Any]:
    """Return an indicator row where every value is ``NaN`` except *ticker*."""
    row: dict[str, Any] = {"ticker": ticker}
    for col in OUTPUT_COLUMNS:
        if col == "ticker":
            continue
        row[col] = float("nan")
    return row
