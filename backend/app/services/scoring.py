"""
Cross-sectional scoring engine for the Ara trading bot.

Takes the indicator DataFrame produced by ``IndicatorEngine`` and:

1. Normalises each indicator into cross-sectional z-scores (mean=0, std=1
   across the ~500-stock universe).
2. Aggregates z-scores into four category scores: trend, momentum, volume,
   and volatility.
3. Applies regime-conditional weights to produce a single composite score.
4. Maps the composite score to a confidence level via a smooth sigmoid.
5. Emits a discrete signal: ``buy``, ``sell``, or ``hold``.

All computation is synchronous — the pipeline orchestrator calls this via
``asyncio.to_thread``.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
import structlog

from app.core.constants import get_sector

logger = structlog.get_logger(__name__)

# ── Regime weight tables ────────────────────────────────────────────────────
# Keys are the six active category z-scores.  All weights sum to 1.0.
# When ``ml_z`` is 0.0 (models unavailable), that factor contributes
# nothing and the composite magnitude is lower — this is by design.
# ``contract_z`` — government contract momentum signal (Phase 4).
# ``ml_z`` — ONNX model prediction z-score (Phase 5).

_REGIME_WEIGHTS: dict[str, dict[str, float]] = {
    "bull": {
        "trend_z": 0.25,
        "momentum_z": 0.15,
        "volume_z": 0.10,
        "volatility_z": 0.10,
        "contract_z": 0.15,
        "ml_z": 0.25,
    },
    "bear": {
        "trend_z": 0.10,
        "momentum_z": 0.25,
        "volume_z": 0.15,
        "volatility_z": 0.15,
        "contract_z": 0.10,
        "ml_z": 0.25,
    },
    "sideways": {
        "trend_z": 0.10,
        "momentum_z": 0.20,
        "volume_z": 0.15,
        "volatility_z": 0.20,
        "contract_z": 0.15,
        "ml_z": 0.20,
    },
    "unknown": {
        "trend_z": 0.20,
        "momentum_z": 0.20,
        "volume_z": 0.15,
        "volatility_z": 0.15,
        "contract_z": 0.10,
        "ml_z": 0.20,
    },
}

# Z-score clipping bounds to prevent outlier domination.
_Z_CLIP_MIN: float = -3.0
_Z_CLIP_MAX: float = 3.0

# Signal thresholds.
_BUY_THRESHOLD: float = 1.5
_SELL_THRESHOLD: float = -1.5

# Sigmoid confidence calibration parameters.
# Maps |composite| → confidence via: conf = L / (1 + exp(-k * (|c| - x0)))
_SIGMOID_L: float = 0.90     # upper asymptote
_SIGMOID_K: float = 2.5      # steepness
_SIGMOID_X0: float = 1.5     # midpoint (|composite| where confidence ≈ L/2)
_SIGMOID_FLOOR: float = 0.35  # minimum confidence


# ── Helpers ─────────────────────────────────────────────────────────────────


def _cross_sectional_zscore(series: pd.Series) -> pd.Series:
    """
    Compute z-scores for *series* across all rows (the stock universe).

    * NaN values are excluded from the mean/std calculation and remain NaN
      in the output (they are later filled with 0.0).
    * If standard deviation is 0 (all values identical), returns zeros to
      avoid division-by-zero.
    * Results are clipped to [−3, +3].
    """
    mean = series.mean()
    std = series.std()

    if std is None or std == 0 or np.isnan(std):
        return pd.Series(0.0, index=series.index)

    z = (series - mean) / std
    return z.clip(lower=_Z_CLIP_MIN, upper=_Z_CLIP_MAX)


def _sigmoid_confidence(composite: float) -> float:
    """
    Map an absolute composite score to a [0, 1] confidence value using a
    shifted sigmoid.

    Calibration targets (approximate):
        |composite| > 2.0  →  ~0.85
        |composite| > 1.5  →  ~0.70
        |composite| > 1.0  →  ~0.55
        |composite| ≤ 1.0  →  ~0.40
    """
    x = abs(composite)
    conf = _SIGMOID_L / (1.0 + np.exp(-_SIGMOID_K * (x - _SIGMOID_X0)))
    return float(max(conf, _SIGMOID_FLOOR))


def _generate_signal(composite: float) -> str:
    """Return ``'buy'``, ``'sell'``, or ``'hold'`` based on composite score."""
    if composite > _BUY_THRESHOLD:
        return "buy"
    if composite < _SELL_THRESHOLD:
        return "sell"
    return "hold"


# ── Scoring Engine ──────────────────────────────────────────────────────────


class ScoringEngine:
    """
    Cross-sectional scoring engine.

    Transforms raw indicator values into z-score-normalised category scores,
    computes a regime-weighted composite score, and generates trade signals.

    Parameters
    ----------
    regime:
        Current market regime.  One of ``'bull'``, ``'bear'``,
        ``'sideways'``, or ``'unknown'``.  Controls the weight profile
        applied to each category score.

    Example
    -------
    ::

        engine = ScoringEngine(regime="bull")
        scored = engine.score(indicators_df)
        buys = scored[scored["signal"] == "buy"]
    """

    def __init__(self, regime: str = "unknown") -> None:
        self._regime: str = regime.lower()
        self._weights: dict[str, float] = _REGIME_WEIGHTS.get(
            self._regime, _REGIME_WEIGHTS["unknown"]
        )
        logger.info(
            "scoring_engine.init",
            regime=self._regime,
            weights=self._weights,
        )

    # ── Public API ──────────────────────────────────────────────────────

    @property
    def regime(self) -> str:
        """The currently configured market regime."""
        return self._regime

    @property
    def weights(self) -> dict[str, float]:
        """Active category weight profile (read-only copy)."""
        return dict(self._weights)

    def set_regime(self, regime: str) -> None:
        """
        Update the market regime and recalculate weight profile.

        Parameters
        ----------
        regime:
            One of ``'bull'``, ``'bear'``, ``'sideways'``, ``'unknown'``.
        """
        regime = regime.lower()
        if regime not in _REGIME_WEIGHTS:
            logger.warning(
                "scoring_engine.unknown_regime",
                requested=regime,
                fallback="unknown",
            )
            regime = "unknown"

        self._regime = regime
        self._weights = _REGIME_WEIGHTS[regime]
        logger.info("scoring_engine.regime_updated", regime=regime, weights=self._weights)

    def score(self, indicators_df: pd.DataFrame) -> pd.DataFrame:
        """
        Score every stock in the indicator universe.

        Parameters
        ----------
        indicators_df:
            DataFrame produced by ``IndicatorEngine`` with one row per ticker
            and columns: ``ticker, close_price, volume, rsi, macd,
            macd_signal, macd_hist, ema_9, ema_21, ema_50, ema_200, adx,
            obv, mfi, bb_upper, bb_lower, bb_width, atr, kc_upper, kc_lower,
            pivot, r1, s1``.

        Returns
        -------
        pd.DataFrame
            Columns: ``ticker, composite_score, confidence, signal,
            trend_z, momentum_z, volume_z, volatility_z, contract_z, ml_z,
            close_price, volume, sector``.
        """
        if indicators_df.empty:
            logger.warning("scoring_engine.empty_input")
            return self._empty_result()

        df = indicators_df.copy()
        n_tickers = len(df)
        logger.info("scoring_engine.scoring_start", tickers=n_tickers, regime=self._regime)

        # ── Step 1: Category z-scores ───────────────────────────────────
        df["trend_z"] = self._compute_trend_z(df)
        df["momentum_z"] = self._compute_momentum_z(df)
        df["volume_z"] = self._compute_volume_z(df)
        df["volatility_z"] = self._compute_volatility_z(df)

        # Use pre-computed contract_z from the pipeline if available;
        # otherwise default to 0 (no contract data yet).
        if "contract_z" not in df.columns:
            df["contract_z"] = 0.0

        # Use pre-computed ml_z from the pipeline if available;
        # otherwise default to 0 (ML models not loaded yet).
        if "ml_z" not in df.columns:
            df["ml_z"] = 0.0

        # ── Step 2: Composite score (weighted sum) ──────────────────────
        category_cols = [
            "trend_z",
            "momentum_z",
            "volume_z",
            "volatility_z",
            "contract_z",
            "ml_z",
        ]
        composite = pd.Series(0.0, index=df.index)
        for col in category_cols:
            weight = self._weights.get(col, 0.0)
            composite += df[col].fillna(0.0) * weight
        df["composite_score"] = composite

        # ── Step 3: Confidence + signal ─────────────────────────────────
        df["confidence"] = df["composite_score"].apply(_sigmoid_confidence)
        df["signal"] = df["composite_score"].apply(_generate_signal)

        # ── Step 4: Attach metadata ─────────────────────────────────────
        df["sector"] = df["ticker"].apply(get_sector)

        # ── Build output DataFrame ──────────────────────────────────────
        output_cols = [
            "ticker",
            "composite_score",
            "confidence",
            "signal",
            "trend_z",
            "momentum_z",
            "volume_z",
            "volatility_z",
            "contract_z",
            "ml_z",
            "close_price",
            "volume",
            "sector",
        ]
        result = df[output_cols].copy()

        # Summary stats for logging.
        signal_counts = result["signal"].value_counts().to_dict()
        logger.info(
            "scoring_engine.scoring_complete",
            tickers=n_tickers,
            signals=signal_counts,
            composite_mean=round(float(result["composite_score"].mean()), 4),
            composite_std=round(float(result["composite_score"].std()), 4),
        )

        return result

    # ── Category score computations ─────────────────────────────────────

    def _compute_trend_z(self, df: pd.DataFrame) -> pd.Series:
        """
        Trend category z-score.

        Components:
        - Short-term EMA crossover:  EMA 9 > EMA 21 → +1, else −1.
        - Long-term EMA crossover:   EMA 50 > EMA 200 → +1, else −1.
        - ADX multiplier:  ADX > 25 → amplify (1.5×), 20–25 → neutral (1.0×),
          < 20 → dampen (0.5×).

        Raw = (short_term + long_term) * adx_multiplier, then z-scored across
        the universe.
        """
        ema_9 = df.get("ema_9", pd.Series(dtype=float))
        ema_21 = df.get("ema_21", pd.Series(dtype=float))
        ema_50 = df.get("ema_50", pd.Series(dtype=float))
        ema_200 = df.get("ema_200", pd.Series(dtype=float))
        adx = df.get("adx", pd.Series(dtype=float))

        # Short-term crossover signal.
        short_term = pd.Series(0.0, index=df.index)
        valid_short = ema_9.notna() & ema_21.notna()
        short_term = short_term.where(~valid_short, np.where(ema_9 > ema_21, 1.0, -1.0))

        # Long-term crossover signal.
        long_term = pd.Series(0.0, index=df.index)
        valid_long = ema_50.notna() & ema_200.notna()
        long_term = long_term.where(~valid_long, np.where(ema_50 > ema_200, 1.0, -1.0))

        # ADX multiplier: strong (>25) → 1.5, moderate (20-25) → 1.0, weak (<20) → 0.5.
        adx_filled = adx.fillna(20.0)  # Neutral if missing.
        adx_mult = np.where(
            adx_filled > 25.0,
            1.5,
            np.where(adx_filled >= 20.0, 1.0, 0.5),
        )

        raw_trend = (short_term + long_term) * adx_mult
        return _cross_sectional_zscore(raw_trend)

    def _compute_momentum_z(self, df: pd.DataFrame) -> pd.Series:
        """
        Momentum category z-score.

        Components:
        - RSI position: linearly maps [30, 70] → [−1, +1].
          RSI < 30 → −1 (oversold), RSI > 70 → +1 (overbought).
        - MACD histogram: positive → bullish, negative → bearish.  Z-scored
          independently then averaged with RSI component.
        """
        rsi = df.get("rsi", pd.Series(dtype=float))
        macd_hist = df.get("macd_hist", pd.Series(dtype=float))

        # RSI transformation: linear map [30, 70] → [−1, +1], clamped.
        rsi_filled = rsi.fillna(50.0)  # Neutral if missing.
        rsi_signal = ((rsi_filled - 50.0) / 20.0).clip(lower=-1.0, upper=1.0)

        # MACD histogram z-score.
        macd_z = _cross_sectional_zscore(macd_hist.fillna(0.0))

        # Combine: equal weight between RSI signal and MACD z.
        # Z-score the RSI signal across universe first for comparability.
        rsi_z = _cross_sectional_zscore(rsi_signal)

        raw_momentum = (rsi_z + macd_z) / 2.0
        return _cross_sectional_zscore(raw_momentum)

    def _compute_volume_z(self, df: pd.DataFrame) -> pd.Series:
        """
        Volume category z-score.

        Components:
        - OBV: cross-sectional z-score of the raw OBV value (rate of change
          would require prior-period data; using raw OBV as the baseline for
          Phase 2).
        - MFI: linearly maps [20, 80] → [−1, +1], clamped (same logic as RSI).
        """
        obv = df.get("obv", pd.Series(dtype=float))
        mfi = df.get("mfi", pd.Series(dtype=float))

        # OBV z-score across the universe.
        obv_z = _cross_sectional_zscore(obv.fillna(0.0))

        # MFI transformation: [20, 80] → [−1, +1].
        mfi_filled = mfi.fillna(50.0)
        mfi_signal = ((mfi_filled - 50.0) / 30.0).clip(lower=-1.0, upper=1.0)
        mfi_z = _cross_sectional_zscore(mfi_signal)

        raw_volume = (obv_z + mfi_z) / 2.0
        return _cross_sectional_zscore(raw_volume)

    def _compute_volatility_z(self, df: pd.DataFrame) -> pd.Series:
        """
        Volatility category z-score.

        Components:
        - BB position: where price sits within Bollinger Bands (0 = lower, 1 = upper).
          Centred around 0.5 so midband → neutral.
        - BB squeeze: narrower bb_width → potential breakout → bullish bias.
          Inverted and z-scored (lower width = higher score).
        - ATR percentile: lower ATR (relative to universe) is generally
          favourable for long positions.  Inverted so lower ATR → higher score.
        """
        close = df.get("close_price", pd.Series(dtype=float))
        bb_upper = df.get("bb_upper", pd.Series(dtype=float))
        bb_lower = df.get("bb_lower", pd.Series(dtype=float))
        bb_width = df.get("bb_width", pd.Series(dtype=float))
        atr = df.get("atr", pd.Series(dtype=float))

        # BB position: (close − lower) / (upper − lower).
        band_range = (bb_upper - bb_lower).replace(0.0, np.nan)
        bb_pos = ((close - bb_lower) / band_range).fillna(0.5)
        # Centre around 0: subtract 0.5 so midband = 0, upper = +0.5, lower = −0.5.
        bb_pos_centred = bb_pos - 0.5
        bb_pos_z = _cross_sectional_zscore(bb_pos_centred)

        # BB squeeze: invert width so narrow bands → higher score.
        bb_width_filled = bb_width.fillna(bb_width.median() if bb_width.notna().any() else 0.0)
        bb_squeeze_z = _cross_sectional_zscore(-bb_width_filled)

        # ATR: lower is more favourable for long → invert.
        atr_filled = atr.fillna(atr.median() if atr.notna().any() else 0.0)
        atr_z = _cross_sectional_zscore(-atr_filled)

        # Combine with equal sub-weights.
        raw_vol = (bb_pos_z + bb_squeeze_z + atr_z) / 3.0
        return _cross_sectional_zscore(raw_vol)

    # ── Utility ─────────────────────────────────────────────────────────

    @staticmethod
    def _empty_result() -> pd.DataFrame:
        """Return an empty DataFrame with the expected output schema."""
        return pd.DataFrame(
            columns=[
                "ticker",
                "composite_score",
                "confidence",
                "signal",
                "trend_z",
                "momentum_z",
                "volume_z",
                "volatility_z",
                "contract_z",
                "ml_z",
                "close_price",
                "volume",
                "sector",
            ]
        )
