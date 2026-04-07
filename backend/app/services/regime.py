"""
Market regime detection for the Ara trading bot.

Classifies the current market environment as **bull**, **bear**, or
**sideways** using rule-based analysis on market-wide indicators.  The
regime classification drives the weight profile in the scoring engine:
different market conditions call for different emphasis on trend,
momentum, volume, and volatility factors.

Phase 5 baseline uses simple rules on SPY / market-average indicators.
Future phases will introduce a Hidden Markov Model (HMM) trained on
historical regime transitions.

Regime rules
------------
* **Bull**: EMA 50 > EMA 200 AND ADX > 20 AND breadth > 60 %
* **Bear**: EMA 50 < EMA 200 AND ADX > 20 AND breadth < 40 %
* **Sideways**: ADX < 20 OR breadth between 40-60 %

Breadth is defined as the percentage of tickers whose close price is
above their 50-period EMA.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import numpy as np
import pandas as pd
import structlog

logger = structlog.get_logger(__name__)

# ── Constants ──────────────────────────────────────────────────────────────

# Regime classifications.
REGIME_BULL: str = "bull"
REGIME_BEAR: str = "bear"
REGIME_SIDEWAYS: str = "sideways"
REGIME_UNKNOWN: str = "unknown"

# ADX thresholds for trend strength.
_ADX_TRENDING: float = 20.0
_ADX_STRONG_TREND: float = 30.0

# Breadth thresholds (percentage of stocks above EMA 50).
_BREADTH_BULLISH: float = 60.0
_BREADTH_BEARISH: float = 40.0

# Volatility thresholds (ATR-based, price-relative).
_VOLATILITY_LOW: float = 0.01   # 1 % of price
_VOLATILITY_HIGH: float = 0.03  # 3 % of price

# History buffer size.
_MAX_HISTORY: int = 20


# ── Regime Detector ────────────────────────────────────────────────────────


class RegimeDetector:
    """
    Detects market regime (bull/bear/sideways) using rule-based analysis.

    The detector is stateful: it maintains the current regime, confidence,
    and a rolling history of the last 20 readings.  Call :meth:`detect`
    on every pipeline cycle with the latest indicator DataFrame.

    The indicator DataFrame should have one row per ticker with at least
    these columns: ``close_price``, ``ema_50``, ``ema_200``, ``adx``,
    ``atr``.  SPY should be included in the universe for the best
    market-level signal; if absent, the detector falls back to universe-
    wide averages.
    """

    def __init__(self) -> None:
        self._current_regime: str = REGIME_UNKNOWN
        self._regime_confidence: float = 0.0
        self._last_updated: str = ""
        self._history: list[dict[str, Any]] = []

        logger.info("regime_detector.init")

    # ── Public API ─────────────────────────────────────────────────────────

    def detect(self, market_data: pd.DataFrame) -> str:
        """
        Analyse market-wide indicators to classify the current regime.

        Parameters
        ----------
        market_data:
            DataFrame with one row per ticker, produced by the indicator
            engine.  Expected columns: ``ticker``, ``close_price``,
            ``ema_50``, ``ema_200``, ``adx``, ``atr``.

        Returns
        -------
        str
            One of ``"bull"``, ``"bear"``, ``"sideways"``, or ``"unknown"``.
        """
        if market_data.empty:
            logger.warning("regime_detector.empty_input")
            return self._current_regime

        try:
            trend_score = self._compute_trend_score(market_data)
            volatility = self._compute_volatility(market_data)
            breadth = self._compute_breadth(market_data)

            regime, confidence = self._classify(trend_score, volatility, breadth)

            self._current_regime = regime
            self._regime_confidence = confidence
            self._last_updated = dt.datetime.now(tz=dt.timezone.utc).isoformat()

            # Record in history.
            self._record_history(regime, confidence, trend_score, volatility, breadth)

            logger.info(
                "regime_detector.detection_complete",
                regime=regime,
                confidence=round(confidence, 3),
                trend_score=round(trend_score, 3),
                volatility=round(volatility, 4),
                breadth=round(breadth, 1),
            )
            return regime

        except Exception as exc:
            logger.error("regime_detector.detection_error", error=str(exc))
            return self._current_regime

    @property
    def regime(self) -> str:
        """Current regime classification."""
        return self._current_regime

    @property
    def confidence(self) -> float:
        """Confidence in the current regime (0-1)."""
        return self._regime_confidence

    def get_regime_info(self) -> dict[str, Any]:
        """
        Full regime report for API endpoints.

        Returns a dict suitable for JSON serialisation with the current
        regime, confidence, last updated timestamp, and recent history.
        """
        return {
            "regime": self._current_regime,
            "confidence": round(self._regime_confidence, 4),
            "last_updated": self._last_updated,
            "history": list(self._history),
        }

    # ── Trend score ────────────────────────────────────────────────────────

    def _compute_trend_score(self, df: pd.DataFrame) -> float:
        """
        Compute a trend score from EMA crossovers and ADX.

        Uses SPY if available, otherwise the universe median.

        Returns a score in [-1, +1]:
        - Positive = bullish trend
        - Negative = bearish trend
        - Near zero = no clear trend
        """
        # Try to use SPY as the market proxy.
        spy_row = df[df["ticker"] == "SPY"] if "ticker" in df.columns else pd.DataFrame()

        if not spy_row.empty:
            ema_50 = self._safe_float(spy_row.iloc[0].get("ema_50"))
            ema_200 = self._safe_float(spy_row.iloc[0].get("ema_200"))
            adx = self._safe_float(spy_row.iloc[0].get("adx"))
        else:
            # Fallback: use universe medians.
            ema_50 = self._safe_median(df, "ema_50")
            ema_200 = self._safe_median(df, "ema_200")
            adx = self._safe_median(df, "adx")

        # EMA crossover direction.
        if np.isnan(ema_50) or np.isnan(ema_200) or ema_200 == 0:
            cross_signal = 0.0
        else:
            # Magnitude of the crossover as a percentage.
            cross_pct = (ema_50 - ema_200) / ema_200
            # Clamp to [-0.05, +0.05] then scale to [-1, +1].
            cross_signal = float(np.clip(cross_pct / 0.05, -1.0, 1.0))

        # ADX multiplier: amplifies the signal when the trend is strong.
        if np.isnan(adx):
            adx_mult = 0.5
        elif adx >= _ADX_STRONG_TREND:
            adx_mult = 1.0
        elif adx >= _ADX_TRENDING:
            # Linear interpolation from 0.5 to 1.0.
            adx_mult = 0.5 + 0.5 * (adx - _ADX_TRENDING) / (
                _ADX_STRONG_TREND - _ADX_TRENDING
            )
        else:
            # Weak trend: dampen the crossover signal.
            adx_mult = adx / _ADX_TRENDING * 0.5

        trend_score = cross_signal * adx_mult
        return float(np.clip(trend_score, -1.0, 1.0))

    # ── Volatility ─────────────────────────────────────────────────────────

    def _compute_volatility(self, df: pd.DataFrame) -> float:
        """
        Compute market-wide volatility as a VIX proxy using ATR.

        Returns the median ATR-to-price ratio across the universe.
        A higher value indicates more volatile (risk-off) conditions.
        """
        close = df.get("close_price", pd.Series(dtype=float))
        atr = df.get("atr", pd.Series(dtype=float))

        if close.empty or atr.empty:
            return 0.0

        # ATR as a fraction of price.
        close_safe = close.replace(0.0, np.nan)
        atr_ratio = (atr / close_safe).dropna()

        if atr_ratio.empty:
            return 0.0

        return float(atr_ratio.median())

    # ── Market breadth ─────────────────────────────────────────────────────

    def _compute_breadth(self, df: pd.DataFrame) -> float:
        """
        Compute market breadth as percentage of stocks above their EMA 50.

        Returns a value in [0, 100].
        """
        close = df.get("close_price", pd.Series(dtype=float))
        ema_50 = df.get("ema_50", pd.Series(dtype=float))

        if close.empty or ema_50.empty:
            return 50.0  # Neutral default.

        # Only consider rows where both values are non-NaN.
        valid = close.notna() & ema_50.notna()
        if valid.sum() == 0:
            return 50.0

        above = (close[valid] > ema_50[valid]).sum()
        total = valid.sum()

        breadth_pct = (above / total) * 100.0
        return float(breadth_pct)

    # ── Classification ─────────────────────────────────────────────────────

    def _classify(
        self,
        trend_score: float,
        volatility: float,
        breadth: float,
    ) -> tuple[str, float]:
        """
        Map indicator scores to a regime classification and confidence.

        Parameters
        ----------
        trend_score:
            Value in [-1, +1] from EMA crossover + ADX analysis.
        volatility:
            Median ATR-to-price ratio (higher = more volatile).
        breadth:
            Percentage of stocks above EMA 50 (0-100).

        Returns
        -------
        tuple[str, float]
            ``(regime, confidence)`` where regime is one of ``"bull"``,
            ``"bear"``, ``"sideways"`` and confidence is in [0, 1].
        """
        # Classify based on the combination of signals.
        is_trending = abs(trend_score) > 0.2
        is_bullish_trend = trend_score > 0.2
        is_bearish_trend = trend_score < -0.2
        is_broad_bull = breadth > _BREADTH_BULLISH
        is_broad_bear = breadth < _BREADTH_BEARISH
        is_high_vol = volatility > _VOLATILITY_HIGH

        # ── Bull regime ────────────────────────────────────────────────
        if is_bullish_trend and is_broad_bull:
            # Strong bull: positive trend + broad participation.
            confidence = self._bull_confidence(trend_score, breadth, volatility)
            return REGIME_BULL, confidence

        # ── Bear regime ────────────────────────────────────────────────
        if is_bearish_trend and is_broad_bear:
            # Strong bear: negative trend + narrow participation.
            confidence = self._bear_confidence(trend_score, breadth, volatility)
            return REGIME_BEAR, confidence

        # ── Sideways / unclear ─────────────────────────────────────────
        # Default to sideways when signals are mixed or weak.
        confidence = self._sideways_confidence(trend_score, breadth, volatility)
        return REGIME_SIDEWAYS, confidence

    def _bull_confidence(
        self,
        trend_score: float,
        breadth: float,
        volatility: float,
    ) -> float:
        """Calculate confidence for a bull regime classification."""
        # Stronger trend -> higher confidence.
        trend_conf = min(abs(trend_score), 1.0)

        # Broader participation -> higher confidence.
        breadth_conf = min((breadth - _BREADTH_BULLISH) / (100.0 - _BREADTH_BULLISH), 1.0)
        breadth_conf = max(breadth_conf, 0.0)

        # Lower volatility -> higher confidence in a bull.
        if volatility <= _VOLATILITY_LOW:
            vol_conf = 1.0
        elif volatility >= _VOLATILITY_HIGH:
            vol_conf = 0.3
        else:
            vol_conf = 1.0 - 0.7 * (volatility - _VOLATILITY_LOW) / (
                _VOLATILITY_HIGH - _VOLATILITY_LOW
            )

        # Weighted average of confidence components.
        confidence = 0.45 * trend_conf + 0.35 * breadth_conf + 0.20 * vol_conf
        return float(np.clip(confidence, 0.1, 0.95))

    def _bear_confidence(
        self,
        trend_score: float,
        breadth: float,
        volatility: float,
    ) -> float:
        """Calculate confidence for a bear regime classification."""
        # Stronger negative trend -> higher confidence.
        trend_conf = min(abs(trend_score), 1.0)

        # Lower breadth -> higher bear confidence.
        breadth_conf = min((_BREADTH_BEARISH - breadth) / _BREADTH_BEARISH, 1.0)
        breadth_conf = max(breadth_conf, 0.0)

        # Higher volatility -> higher bear confidence (bears are volatile).
        if volatility >= _VOLATILITY_HIGH:
            vol_conf = 1.0
        elif volatility <= _VOLATILITY_LOW:
            vol_conf = 0.3
        else:
            vol_conf = 0.3 + 0.7 * (volatility - _VOLATILITY_LOW) / (
                _VOLATILITY_HIGH - _VOLATILITY_LOW
            )

        confidence = 0.45 * trend_conf + 0.35 * breadth_conf + 0.20 * vol_conf
        return float(np.clip(confidence, 0.1, 0.95))

    def _sideways_confidence(
        self,
        trend_score: float,
        breadth: float,
        volatility: float,
    ) -> float:
        """Calculate confidence for a sideways regime classification."""
        # Weaker trend -> higher sideways confidence.
        trend_conf = 1.0 - min(abs(trend_score) / 0.5, 1.0)

        # Breadth near 50% -> higher sideways confidence.
        breadth_dist = abs(breadth - 50.0)
        breadth_conf = 1.0 - min(breadth_dist / 30.0, 1.0)

        # Moderate volatility -> higher sideways confidence.
        mid_vol = (_VOLATILITY_LOW + _VOLATILITY_HIGH) / 2.0
        vol_dist = abs(volatility - mid_vol)
        vol_range = (_VOLATILITY_HIGH - _VOLATILITY_LOW) / 2.0
        vol_conf = 1.0 - min(vol_dist / vol_range, 1.0) if vol_range > 0 else 0.5

        confidence = 0.40 * trend_conf + 0.35 * breadth_conf + 0.25 * vol_conf
        return float(np.clip(confidence, 0.1, 0.85))

    # ── History ────────────────────────────────────────────────────────────

    def _record_history(
        self,
        regime: str,
        confidence: float,
        trend_score: float,
        volatility: float,
        breadth: float,
    ) -> None:
        """Append the current reading to the rolling history buffer."""
        entry = {
            "regime": regime,
            "confidence": round(confidence, 4),
            "trend_score": round(trend_score, 4),
            "volatility": round(volatility, 6),
            "breadth": round(breadth, 2),
            "timestamp": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
        }
        self._history.append(entry)

        # Trim to the most recent readings.
        if len(self._history) > _MAX_HISTORY:
            self._history = self._history[-_MAX_HISTORY:]

    # ── Utilities ──────────────────────────────────────────────────────────

    @staticmethod
    def _safe_float(val: Any) -> float:
        """Coerce a value to float, returning NaN on failure."""
        if val is None:
            return float("nan")
        try:
            f = float(val)
            return f if not np.isnan(f) and not np.isinf(f) else float("nan")
        except (TypeError, ValueError):
            return float("nan")

    @staticmethod
    def _safe_median(df: pd.DataFrame, col: str) -> float:
        """Return the median of a column, or NaN if unavailable."""
        if col not in df.columns:
            return float("nan")
        series = pd.to_numeric(df[col], errors="coerce")
        med = series.median()
        return float(med) if not np.isnan(med) else float("nan")
