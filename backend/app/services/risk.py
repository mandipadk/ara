"""
Risk management service for the Ara trading bot.

Provides position sizing recommendations, stop-loss / take-profit
suggestions, sector concentration warnings, and correlation analysis.

All methods are synchronous — callers can offload to a thread via
``asyncio.to_thread()`` when invoked from async context.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

# ── Hardcoded earnings calendar (placeholder) ────────────────────────────────
# In production this would come from an API (e.g. Finnhub, Polygon.io).

_EARNINGS_CALENDAR: dict[str, str] = {
    "AAPL": "2026-04-18",
    "MSFT": "2026-04-22",
    "GOOGL": "2026-04-24",
    "AMZN": "2026-04-27",
    "META": "2026-04-29",
    "NVDA": "2026-05-20",
    "TSLA": "2026-04-15",
}

# ── Hardcoded sector-to-ticker mapping for correlation proxy ─────────────────
# In production we would compute rolling correlation from historical returns.

_TICKER_SECTORS: dict[str, str] = {
    "AAPL": "Information Technology",
    "MSFT": "Information Technology",
    "GOOGL": "Communication Services",
    "AMZN": "Consumer Discretionary",
    "META": "Communication Services",
    "NVDA": "Information Technology",
    "TSLA": "Consumer Discretionary",
    "JPM": "Financials",
    "BAC": "Financials",
    "GS": "Financials",
    "XOM": "Energy",
    "CVX": "Energy",
    "LMT": "Industrials",
    "RTX": "Industrials",
    "NOC": "Industrials",
    "BA": "Industrials",
    "JNJ": "Health Care",
    "PFE": "Health Care",
    "UNH": "Health Care",
}

# Approximate pairwise correlations for highly-correlated pairs.
# Keyed by frozenset({tickerA, tickerB}) → correlation.
_CORRELATION_TABLE: dict[frozenset[str], float] = {
    frozenset({"AAPL", "MSFT"}): 0.85,
    frozenset({"AAPL", "NVDA"}): 0.78,
    frozenset({"MSFT", "NVDA"}): 0.82,
    frozenset({"GOOGL", "META"}): 0.80,
    frozenset({"AMZN", "TSLA"}): 0.55,
    frozenset({"JPM", "BAC"}): 0.90,
    frozenset({"JPM", "GS"}): 0.88,
    frozenset({"BAC", "GS"}): 0.86,
    frozenset({"XOM", "CVX"}): 0.92,
    frozenset({"LMT", "RTX"}): 0.83,
    frozenset({"LMT", "NOC"}): 0.81,
    frozenset({"RTX", "NOC"}): 0.79,
    frozenset({"JNJ", "PFE"}): 0.60,
    frozenset({"JNJ", "UNH"}): 0.58,
}


# ── Risk Manager ─────────────────────────────────────────────────────────────


class RiskManager:
    """
    Position sizing recommendations, stop-loss suggestions,
    sector concentration warnings, and correlation analysis.

    Default parameters:
    - Risk per trade: 2% of portfolio
    - Stop-loss: 1.5x ATR
    - Max position size: 5% of portfolio
    - Sector concentration limit: 3 active signals
    - Correlation warning threshold: 0.80
    - Earnings proximity warning: 14 days
    """

    def __init__(
        self,
        default_risk_pct: float = 0.02,
        default_portfolio_value: float = 100_000.0,
        default_stop_multiplier: float = 1.5,
        max_position_pct: float = 0.05,
        sector_concentration_limit: int = 3,
        correlation_threshold: float = 0.80,
        earnings_warning_days: int = 14,
    ) -> None:
        self.default_risk_pct = default_risk_pct
        self.default_portfolio_value = default_portfolio_value
        self.default_stop_multiplier = default_stop_multiplier
        self.max_position_pct = max_position_pct
        self.sector_concentration_limit = sector_concentration_limit
        self.correlation_threshold = correlation_threshold
        self.earnings_warning_days = earnings_warning_days

        logger.info(
            "risk_manager.init",
            risk_pct=default_risk_pct,
            portfolio_value=default_portfolio_value,
            stop_multiplier=default_stop_multiplier,
        )

    # ── Primary API ──────────────────────────────────────────────────────

    def analyze_signal(
        self,
        signal: dict[str, Any],
        portfolio_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Enhance a trade signal with risk management recommendations.

        Parameters
        ----------
        signal:
            Must contain at minimum: ``ticker``, ``signal`` (buy/sell),
            ``composite_score``, ``close_price``.  Optionally: ``atr``,
            ``sector``.
        portfolio_context:
            Optional dict with ``portfolio_value`` and ``existing_signals``
            (list of signal dicts for currently open positions).

        Returns
        -------
        dict with keys: ``position_size``, ``stop_loss``, ``take_profit``,
        ``warnings``.
        """
        ticker: str = signal.get("ticker", "UNKNOWN")
        signal_type: str = signal.get("signal", "buy")
        price: float = float(signal.get("close_price", 0.0))
        atr: float = float(signal.get("atr", price * 0.02))  # fallback: 2% of price

        portfolio_value = self.default_portfolio_value
        existing_signals: list[dict[str, Any]] = []

        if portfolio_context:
            portfolio_value = float(
                portfolio_context.get("portfolio_value", self.default_portfolio_value)
            )
            existing_signals = portfolio_context.get("existing_signals", [])

        # ── Position sizing ──────────────────────────────────────────────
        position_size = self.compute_position_size(
            price=price,
            atr=atr,
            risk_pct=self.default_risk_pct,
            portfolio_value=portfolio_value,
        )

        # ── Stop loss ────────────────────────────────────────────────────
        stop_loss = self.compute_stop_loss(
            price=price,
            atr=atr,
            signal_type=signal_type,
            multiplier=self.default_stop_multiplier,
        )

        # ── Take profit ──────────────────────────────────────────────────
        take_profit = self._compute_take_profit(
            price=price,
            stop_loss_price=stop_loss["price"],
            signal_type=signal_type,
        )

        # ── Warnings ─────────────────────────────────────────────────────
        warnings: list[dict[str, str]] = []

        sector_warning = self.check_sector_concentration(signal, existing_signals)
        if sector_warning:
            warnings.append(sector_warning)

        existing_tickers = [s.get("ticker", "") for s in existing_signals]
        correlation_warning = self.check_correlation(
            new_ticker=ticker,
            existing_tickers=existing_tickers,
            correlation_threshold=self.correlation_threshold,
        )
        if correlation_warning:
            warnings.append(correlation_warning)

        event_warning = self.check_event_proximity(ticker)
        if event_warning:
            warnings.append(event_warning)

        logger.info(
            "risk_manager.analysis_complete",
            ticker=ticker,
            signal_type=signal_type,
            position_pct=position_size["suggested_pct"],
            warnings_count=len(warnings),
        )

        return {
            "position_size": position_size,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "warnings": warnings,
        }

    # ── Position Sizing ──────────────────────────────────────────────────

    def compute_position_size(
        self,
        price: float,
        atr: float,
        risk_pct: float = 0.02,
        portfolio_value: float = 100_000.0,
    ) -> dict[str, Any]:
        """
        ATR-based position sizing.

        Formula:
            risk_amount = portfolio_value * risk_pct
            risk_per_share = atr * stop_multiplier
            max_shares = floor(risk_amount / risk_per_share)
            position_value = max_shares * price
            suggested_pct = position_value / portfolio_value
            Cap at max_position_pct of portfolio
        """
        if price <= 0 or atr <= 0:
            return {
                "method": "atr_based",
                "suggested_pct": 0.0,
                "max_shares": 0,
                "rationale": "Insufficient price or ATR data for sizing.",
            }

        risk_amount = portfolio_value * risk_pct
        risk_per_share = atr * self.default_stop_multiplier

        if risk_per_share <= 0:
            risk_per_share = price * 0.03  # fallback: 3% of price

        max_shares = int(risk_amount / risk_per_share)

        # Cap position at max_position_pct of portfolio
        max_position_value = portfolio_value * self.max_position_pct
        max_shares_by_cap = int(max_position_value / price) if price > 0 else 0
        max_shares = min(max_shares, max_shares_by_cap)
        max_shares = max(max_shares, 0)

        position_value = max_shares * price
        suggested_pct = round((position_value / portfolio_value) * 100, 2) if portfolio_value > 0 else 0.0

        return {
            "method": "atr_based",
            "suggested_pct": suggested_pct,
            "max_shares": max_shares,
            "rationale": (
                f"Based on ATR of ${atr:.2f} and {risk_pct:.0%} risk per trade. "
                f"Max {self.max_position_pct:.0%} of portfolio."
            ),
        }

    # ── Stop Loss ────────────────────────────────────────────────────────

    def compute_stop_loss(
        self,
        price: float,
        atr: float,
        signal_type: str,
        multiplier: float = 1.5,
    ) -> dict[str, Any]:
        """
        ATR-based stop loss.

        For buys:  stop = price - (atr * multiplier)
        For sells: stop = price + (atr * multiplier)
        """
        distance = atr * multiplier

        if signal_type == "sell":
            stop_price = round(price + distance, 2)
        else:
            stop_price = round(price - distance, 2)

        pct_from_entry = round((distance / price) * 100, 2) if price > 0 else 0.0

        return {
            "price": stop_price,
            "pct_from_entry": pct_from_entry,
            "method": "atr_multiple",
            "atr": round(atr, 2),
            "multiplier": multiplier,
        }

    # ── Take Profit ──────────────────────────────────────────────────────

    def _compute_take_profit(
        self,
        price: float,
        stop_loss_price: float,
        signal_type: str,
        min_rr_ratio: float = 2.0,
    ) -> dict[str, Any]:
        """
        Compute take-profit target using a minimum risk-reward ratio.

        The take-profit distance is at least ``min_rr_ratio`` times the
        stop-loss distance from entry.
        """
        risk_distance = abs(price - stop_loss_price)
        reward_distance = risk_distance * min_rr_ratio

        if signal_type == "sell":
            tp_price = round(price - reward_distance, 2)
        else:
            tp_price = round(price + reward_distance, 2)

        pct_from_entry = round((reward_distance / price) * 100, 2) if price > 0 else 0.0
        rr_ratio = round(min_rr_ratio, 2)

        return {
            "price": tp_price,
            "pct_from_entry": pct_from_entry,
            "risk_reward_ratio": rr_ratio,
        }

    # ── Sector Concentration ─────────────────────────────────────────────

    def check_sector_concentration(
        self,
        new_signal: dict[str, Any],
        existing_signals: list[dict[str, Any]],
    ) -> dict[str, str] | None:
        """
        Warn if too many active signals share the same sector.

        Returns a warning dict or None.
        """
        new_ticker = new_signal.get("ticker", "")
        new_sector = new_signal.get(
            "sector", _TICKER_SECTORS.get(new_ticker, "Unknown")
        )

        if not new_sector or new_sector == "Unknown":
            return None

        same_sector_count = 0
        for sig in existing_signals:
            sig_ticker = sig.get("ticker", "")
            sig_sector = sig.get(
                "sector", _TICKER_SECTORS.get(sig_ticker, "Unknown")
            )
            if sig_sector == new_sector:
                same_sector_count += 1

        if same_sector_count >= self.sector_concentration_limit:
            return {
                "type": "sector_concentration",
                "message": (
                    f"{same_sector_count} existing {new_sector} signals"
                ),
                "severity": "medium" if same_sector_count == self.sector_concentration_limit else "high",
            }

        return None

    # ── Correlation Check ────────────────────────────────────────────────

    def check_correlation(
        self,
        new_ticker: str,
        existing_tickers: list[str],
        correlation_threshold: float = 0.80,
    ) -> dict[str, str] | None:
        """
        Warn about highly correlated positions.

        Uses the hardcoded correlation table as a proxy.  In production
        this would compute rolling correlation from historical returns.
        """
        for existing in existing_tickers:
            pair = frozenset({new_ticker, existing})
            corr = _CORRELATION_TABLE.get(pair)
            if corr is not None and corr >= correlation_threshold:
                return {
                    "type": "correlation",
                    "message": (
                        f"{corr:.2f} correlation with existing {existing} signal"
                    ),
                    "severity": "high" if corr >= 0.85 else "medium",
                }

        return None

    # ── Event Proximity ──────────────────────────────────────────────────

    def check_event_proximity(self, ticker: str) -> dict[str, str] | None:
        """
        Check for upcoming earnings or major events.

        Returns a warning if earnings are within ``earnings_warning_days``.
        """
        earnings_date_str = _EARNINGS_CALENDAR.get(ticker)
        if not earnings_date_str:
            return None

        try:
            earnings_date = dt.date.fromisoformat(earnings_date_str)
        except ValueError:
            return None

        today = dt.date.today()
        days_until = (earnings_date - today).days

        if 0 < days_until <= self.earnings_warning_days:
            severity = "high" if days_until <= 7 else "medium"
            return {
                "type": "earnings_proximity",
                "message": f"{ticker} earnings in {days_until} days ({earnings_date_str})",
                "severity": severity,
            }

        if days_until == 0:
            return {
                "type": "earnings_proximity",
                "message": f"{ticker} reports earnings TODAY ({earnings_date_str})",
                "severity": "high",
            }

        return None
