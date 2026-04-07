"""
Analysis API — technical indicators, scoring, regime, risk, and distribution.

Endpoints for querying the current market regime, analysis snapshots,
factor score distributions, and per-ticker risk management analysis.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app.core.security import verify_api_key
from app.services.risk import RiskManager

router = APIRouter(prefix="/api/v1/analysis", tags=["analysis"])

# Singleton risk manager — shared across requests.
_risk_manager = RiskManager()


@router.get("/regime", dependencies=[Depends(verify_api_key)])
async def get_market_regime(request: Request) -> dict[str, Any]:
    """
    Return the current market-regime classification.

    The regime (bull / bear / sideways / unknown) is determined by the
    scoring engine and controls the weight profile applied to each
    category z-score when computing composite signals.
    """
    pipeline = request.app.state.pipeline
    scoring = pipeline.scoring_engine

    return {
        "regime": scoring.regime,
        "weights": scoring.weights,
        "description": _regime_descriptions.get(
            scoring.regime,
            "Market regime has not been classified yet.",
        ),
    }


@router.get("/snapshot-stats", dependencies=[Depends(verify_api_key)])
async def get_snapshot_stats(request: Request) -> dict[str, Any]:
    """
    Return aggregate statistics about the latest analysis cycle.

    Includes signal distribution, mean composite score, and pipeline
    health metrics.
    """
    pipeline = request.app.state.pipeline
    metrics = request.app.state.metrics

    return {
        "last_poll_at": pipeline.last_poll_at or None,
        "last_poll_duration_ms": round(pipeline.last_poll_duration_ms, 2),
        "is_running": pipeline.is_running,
        "regime": pipeline.scoring_engine.regime,
        "signals_today": metrics.signals_today,
        "errors_today": metrics.errors_today,
        "total_polls": metrics.total_polls,
    }


@router.get("/risk/{ticker}", dependencies=[Depends(verify_api_key)])
async def get_risk_analysis(ticker: str, request: Request) -> dict[str, Any]:
    """
    Risk management analysis for a specific ticker.

    Returns position sizing recommendations, stop-loss / take-profit
    levels, and any warnings (sector concentration, earnings proximity,
    correlation with open positions).

    The response uses mock / default ATR values when the pipeline does
    not have a fresh analysis snapshot for the requested ticker.
    """
    ticker = ticker.upper()
    pipeline = request.app.state.pipeline

    # Try to find the ticker in the latest scored DataFrame.
    signal_data: dict[str, Any] = {
        "ticker": ticker,
        "signal": "buy",
        "close_price": 0.0,
        "atr": 0.0,
        "sector": "Unknown",
    }

    scored_df = getattr(pipeline, "last_scored_df", None)
    if scored_df is not None and not scored_df.empty:
        row = scored_df[scored_df["ticker"] == ticker]
        if not row.empty:
            r = row.iloc[0]
            signal_data.update(
                {
                    "signal": str(r.get("signal", "buy")),
                    "close_price": float(r.get("close_price", 0.0)),
                    "composite_score": float(r.get("composite_score", 0.0)),
                    "sector": str(r.get("sector", "Unknown")),
                }
            )
            # ATR may live on the indicators DF, not the scored DF.
            indicators_df = getattr(pipeline, "last_indicators_df", None)
            if indicators_df is not None and not indicators_df.empty:
                ind_row = indicators_df[indicators_df["ticker"] == ticker]
                if not ind_row.empty:
                    atr_val = ind_row.iloc[0].get("atr")
                    if atr_val is not None:
                        import math

                        atr_f = float(atr_val)
                        if not math.isnan(atr_f):
                            signal_data["atr"] = atr_f

    # Fallback: if no price data, use a placeholder so the endpoint
    # still returns a useful structure with mock values.
    if signal_data["close_price"] == 0.0:
        _mock = _MOCK_TICKER_DATA.get(ticker, {"price": 150.0, "atr": 3.5})
        signal_data["close_price"] = _mock["price"]
        signal_data["atr"] = _mock["atr"]

    # Gather existing open signals for portfolio context.
    existing_signals: list[dict[str, Any]] = []
    if scored_df is not None and not scored_df.empty:
        open_df = scored_df[scored_df["signal"].isin(["buy", "sell"])]
        open_df = open_df[open_df["ticker"] != ticker]
        for _, r in open_df.iterrows():
            existing_signals.append(
                {
                    "ticker": str(r.get("ticker", "")),
                    "signal": str(r.get("signal", "")),
                    "sector": str(r.get("sector", "Unknown")),
                }
            )

    portfolio_context = {
        "portfolio_value": 100_000.0,
        "existing_signals": existing_signals,
    }

    result = _risk_manager.analyze_signal(signal_data, portfolio_context)
    result["ticker"] = ticker
    return result


@router.get("/distribution", dependencies=[Depends(verify_api_key)])
async def get_score_distribution(request: Request) -> dict[str, Any]:
    """
    Distribution of composite scores across the stock universe.

    Returns bin counts for the histogram and summary statistics.
    """
    pipeline = request.app.state.pipeline
    scored_df = getattr(pipeline, "last_scored_df", None)

    bins = [
        {"bin": "< -2", "count": 0, "label": "Strong Sell"},
        {"bin": "-2 to -1", "count": 0, "label": "Sell"},
        {"bin": "-1 to 0", "count": 0, "label": "Weak Sell"},
        {"bin": "0 to 1", "count": 0, "label": "Weak Buy"},
        {"bin": "1 to 2", "count": 0, "label": "Buy"},
        {"bin": "> 2", "count": 0, "label": "Strong Buy"},
    ]

    total = 0
    mean_score = 0.0
    std_score = 0.0

    if scored_df is not None and not scored_df.empty and "composite_score" in scored_df.columns:
        scores = scored_df["composite_score"].dropna()
        total = len(scores)

        if total > 0:
            mean_score = round(float(scores.mean()), 4)
            std_score = round(float(scores.std()), 4)

            bins[0]["count"] = int((scores < -2).sum())
            bins[1]["count"] = int(((scores >= -2) & (scores < -1)).sum())
            bins[2]["count"] = int(((scores >= -1) & (scores < 0)).sum())
            bins[3]["count"] = int(((scores >= 0) & (scores < 1)).sum())
            bins[4]["count"] = int(((scores >= 1) & (scores < 2)).sum())
            bins[5]["count"] = int((scores >= 2).sum())
    else:
        # Return mock distribution when no live data is available.
        bins = [
            {"bin": "< -2", "count": 12, "label": "Strong Sell"},
            {"bin": "-2 to -1", "count": 38, "label": "Sell"},
            {"bin": "-1 to 0", "count": 156, "label": "Weak Sell"},
            {"bin": "0 to 1", "count": 168, "label": "Weak Buy"},
            {"bin": "1 to 2", "count": 45, "label": "Buy"},
            {"bin": "> 2", "count": 18, "label": "Strong Buy"},
        ]
        total = 437
        mean_score = 0.12
        std_score = 0.98

    return {
        "bins": bins,
        "total": total,
        "mean": mean_score,
        "std": std_score,
    }


# ── Lookup tables ───────────────────────────────────────────────────────────

_regime_descriptions: dict[str, str] = {
    "bull": (
        "Low-volatility bullish regime detected.  Trend-following signals "
        "are weighted more heavily (0.30 trend, 0.25 volatility)."
    ),
    "bear": (
        "High-volatility bearish regime detected.  Momentum reversals and "
        "volatility signals are weighted more heavily (0.30 each)."
    ),
    "sideways": (
        "Range-bound / choppy market regime.  All factor categories are "
        "weighted equally (0.25 each)."
    ),
    "unknown": (
        "Regime has not been determined yet.  Equal weights (0.25) are "
        "applied to all factor categories."
    ),
}

# Mock price/ATR data for tickers when the pipeline has no live snapshot.
_MOCK_TICKER_DATA: dict[str, dict[str, float]] = {
    "AAPL": {"price": 198.45, "atr": 3.50},
    "MSFT": {"price": 432.10, "atr": 6.80},
    "GOOGL": {"price": 175.20, "atr": 4.10},
    "AMZN": {"price": 192.75, "atr": 5.20},
    "META": {"price": 520.30, "atr": 9.50},
    "NVDA": {"price": 875.50, "atr": 18.40},
    "TSLA": {"price": 245.30, "atr": 8.90},
    "JPM": {"price": 198.20, "atr": 3.10},
    "XOM": {"price": 112.40, "atr": 2.30},
    "LMT": {"price": 465.80, "atr": 6.20},
    "BA": {"price": 182.50, "atr": 5.60},
    "RTX": {"price": 105.30, "atr": 2.10},
}
