"""
Signal generation service.

Takes scored data from the ``ScoringEngine`` and produces a list of
actionable trade signals suitable for Supabase persistence and email
alerting.

Responsibilities:
* Filter out *hold* signals (only *buy* and *sell* propagate).
* Deduplicate: suppress repeated same-direction signals for a ticker
  within a 30-minute cooldown window, **unless** the direction flips.
* Cap output at 20 signals per cycle to prevent flooding downstream
  consumers (Supabase inserts, email queue).
* Attach human-readable *factors* explaining **why** each signal fired.
"""

from __future__ import annotations

import datetime as dt
import time
from typing import Any

import pandas as pd
import structlog

logger = structlog.get_logger(__name__)

# ── Module-level constants ──────────────────────────────────────────────────

_MAX_SIGNALS_PER_CYCLE = 20

# Z-score thresholds used to generate human-readable factor labels.
_STRONG_THRESHOLD = 1.5
_MODERATE_THRESHOLD = 0.5


class SignalGenerator:
    """
    Filters scored stocks into actionable signals, applies deduplication,
    and formats them for Supabase insertion and email alerting.
    """

    def __init__(self) -> None:
        # Track recently emitted signals to avoid duplicates.
        # Key: ticker, Value: (signal_type, monotonic timestamp)
        self._recent_signals: dict[str, tuple[str, float]] = {}
        self._SIGNAL_COOLDOWN_SECONDS: int = 1800  # 30 min between same signal for same ticker

    # ── Public interface ────────────────────────────────────────────────────

    def generate(
        self,
        scores_df: pd.DataFrame,
        regime: str = "unknown",
    ) -> list[dict[str, Any]]:
        """
        Given a scored DataFrame, produce a list of actionable signal dicts.

        Each signal dict contains:

        - **ticker** -- stock symbol (``str``)
        - **signal** -- ``"buy"`` or ``"sell"``
        - **composite_score** -- overall z-score (``float``)
        - **confidence** -- model confidence 0-1 (``float``)
        - **factors** -- JSON-serialisable dict of contributing factors
        - **sector** -- GICS sector (``str``)
        - **price** -- latest close price (``float``)
        - **regime** -- current market regime label (``str``)
        - **ts** -- UTC ISO-8601 timestamp (``str``)

        Only returns *buy* / *sell* signals (not *hold*).  Applies dedup
        cooldown so the same ticker + signal is not emitted repeatedly.
        Sorts by ``|composite_score|`` descending (strongest signals first)
        and caps at 20 signals per cycle.

        Parameters
        ----------
        scores_df:
            DataFrame produced by ``ScoringEngine`` with at least the columns
            ``ticker, composite_score, confidence, signal, trend_z, momentum_z,
            volume_z, volatility_z, contract_z, ml_z, close_price, volume,
            sector``.
        regime:
            Current market regime label (e.g. ``"bull"``, ``"bear"``,
            ``"choppy"``).

        Returns
        -------
        list[dict[str, Any]]
            Actionable signal dicts ready for Supabase insertion.
        """
        if scores_df is None or scores_df.empty:
            logger.debug("signals.generate.empty_input")
            return []

        # Housekeeping: purge stale cooldown entries before processing.
        self.cleanup_stale()

        # 1. Filter to buy/sell only.
        actionable = scores_df[scores_df["signal"].isin(("buy", "sell"))].copy()
        if actionable.empty:
            logger.info("signals.generate.no_actionable", total_scored=len(scores_df))
            return []

        # 2. Sort by absolute composite score descending (strongest first).
        actionable["_abs_score"] = actionable["composite_score"].abs()
        actionable = actionable.sort_values("_abs_score", ascending=False)

        # 3. Build signal dicts, applying dedup.
        now_iso = dt.datetime.now(tz=dt.timezone.utc).isoformat()
        signals: list[dict[str, Any]] = []

        for _, row in actionable.iterrows():
            ticker: str = row["ticker"]
            signal_type: str = row["signal"]

            if self._is_duplicate(ticker, signal_type):
                logger.debug(
                    "signals.generate.dedup_suppressed",
                    ticker=ticker,
                    signal=signal_type,
                )
                continue

            signal_dict: dict[str, Any] = {
                "ticker": ticker,
                "signal": signal_type,
                "composite_score": round(float(row["composite_score"]), 4),
                "confidence": round(float(row["confidence"]), 4),
                "factors": self._build_factors(row),
                "sector": str(row.get("sector", "")),
                "price": round(float(row.get("close_price", 0)), 2),
                "regime": regime,
                "ts": now_iso,
            }
            signals.append(signal_dict)

            # Record emission for future dedup checks.
            self._recent_signals[ticker] = (signal_type, time.monotonic())

            if len(signals) >= _MAX_SIGNALS_PER_CYCLE:
                logger.info(
                    "signals.generate.cap_reached",
                    cap=_MAX_SIGNALS_PER_CYCLE,
                    remaining_candidates=len(actionable) - (signals.__len__()),
                )
                break

        logger.info(
            "signals.generate.complete",
            total_scored=len(scores_df),
            actionable=len(actionable),
            emitted=len(signals),
            regime=regime,
        )
        return signals

    # ── Factor explanation ──────────────────────────────────────────────────

    def _build_factors(self, row: pd.Series) -> dict[str, Any]:
        """
        Build a human-readable factors dict explaining **why** this signal
        fired.

        The dict is JSON-serialisable and intended for a Supabase JSONB
        column as well as email alert bodies.

        Example output::

            {
                "trend":      {"value": 1.8, "label": "Strong bullish trend"},
                "momentum":   {"value": 1.2, "label": "Bullish momentum"},
                "volume":     {"value": 0.8, "label": "Above-average volume"},
                "volatility": {"value": -0.5, "label": "Normal volatility"},
                "contract":   {"value": 0.3, "label": "Neutral contract activity"},
                "ml":         {"value": 0.6, "label": "Mild ML bullish"},
                "top_factor": "trend",
            }
        """
        factor_columns = {
            "trend": "trend_z",
            "momentum": "momentum_z",
            "volume": "volume_z",
            "volatility": "volatility_z",
            "contract": "contract_z",
            "ml": "ml_z",
        }

        factors: dict[str, Any] = {}
        max_abs_value = 0.0
        top_factor = "trend"  # default fallback

        for name, col in factor_columns.items():
            value = float(row.get(col, 0.0))
            label = self._z_score_label(name, value)
            factors[name] = {"value": round(value, 4), "label": label}

            if abs(value) > max_abs_value:
                max_abs_value = abs(value)
                top_factor = name

        factors["top_factor"] = top_factor
        return factors

    # ── Deduplication ───────────────────────────────────────────────────────

    def _is_duplicate(self, ticker: str, signal_type: str) -> bool:
        """
        Check if this signal was recently emitted (within cooldown).

        A signal is considered a duplicate if **both** conditions hold:

        1. The same ticker was emitted within ``_SIGNAL_COOLDOWN_SECONDS``.
        2. The signal direction has **not** flipped (e.g. buy -> sell).

        Direction flips always pass through immediately.
        """
        previous = self._recent_signals.get(ticker)
        if previous is None:
            return False

        prev_signal, prev_ts = previous
        elapsed = time.monotonic() - prev_ts

        # Direction flip: always emit immediately.
        if prev_signal != signal_type:
            return False

        # Same direction: suppress if within cooldown window.
        return elapsed < self._SIGNAL_COOLDOWN_SECONDS

    def cleanup_stale(self) -> None:
        """Remove expired entries from the recent signals cache."""
        now = time.monotonic()
        stale_tickers = [
            ticker
            for ticker, (_signal, ts) in self._recent_signals.items()
            if now - ts >= self._SIGNAL_COOLDOWN_SECONDS
        ]
        for ticker in stale_tickers:
            del self._recent_signals[ticker]

        if stale_tickers:
            logger.debug("signals.cleanup_stale", removed=len(stale_tickers))

    # ── Internal helpers ────────────────────────────────────────────────────

    @staticmethod
    def _z_score_label(factor_name: str, value: float) -> str:
        """
        Return a short human-readable label for a z-score value.

        The wording is factor-aware so that, e.g., a negative volatility
        z-score is described as *Low volatility* rather than *Bearish
        volatility*.
        """
        abs_val = abs(value)
        is_positive = value >= 0

        # Volatility uses different semantics (high vol = risky, not bullish).
        if factor_name == "volatility":
            if abs_val >= _STRONG_THRESHOLD:
                return "High volatility" if is_positive else "Low volatility"
            if abs_val >= _MODERATE_THRESHOLD:
                return "Elevated volatility" if is_positive else "Subdued volatility"
            return "Normal volatility"

        # Volume uses above/below language.
        if factor_name == "volume":
            if abs_val >= _STRONG_THRESHOLD:
                return "Very high volume" if is_positive else "Very low volume"
            if abs_val >= _MODERATE_THRESHOLD:
                return "Above-average volume" if is_positive else "Below-average volume"
            return "Average volume"

        # Directional factors (trend, momentum, contract, ml).
        strength = "Strong" if abs_val >= _STRONG_THRESHOLD else "Moderate" if abs_val >= _MODERATE_THRESHOLD else "Mild"
        direction = "bullish" if is_positive else "bearish"
        if abs_val < _MODERATE_THRESHOLD:
            return f"Neutral {factor_name}"
        return f"{strength} {direction} {factor_name}"
