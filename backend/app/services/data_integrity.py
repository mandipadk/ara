"""
Data integrity checker — daily reconciliation of the data pipeline.

Runs a suite of checks against D1 (time-series bars) and Supabase
(analysis snapshots, bot status) to verify that the pipeline is
producing the expected volume and freshness of data.

Designed to run once per day after market close, but individual checks
can be invoked ad-hoc via the ``/health/integrity`` endpoint.

Checks
------
1. **Bar count** — expected ~500 tickers x 78 bars/day = ~39,000 bars.
2. **Gap detection** — find tickers missing bars in the last trading day.
3. **Stale snapshots** — analysis_snapshots not updated recently during
   market hours.
4. **Storage estimate** — approximate D1 usage based on row counts.
5. **Error rate** — errors_today vs signals_today ratio from bot_status.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import structlog

from app.core.constants import (
    MARKET_CLOSE,
    MARKET_OPEN,
    ET,
    SP500_TICKERS,
    is_market_open,
)

logger = structlog.get_logger(__name__)

# ── Thresholds ──────────────────────────────────────────────────────────────

# Regular trading day: 6.5 hours = 390 minutes = 78 five-minute bars per ticker.
_BARS_PER_TICKER_PER_DAY = 78
_EXPECTED_TICKERS = len(SP500_TICKERS)  # ~503

# We tolerate +-20% variance in daily bar counts.
_BAR_COUNT_TOLERANCE = 0.20

# A snapshot older than this many minutes is considered stale during market hours.
_SNAPSHOT_STALE_MINUTES = 15

# Approximate bytes per D1 row (8 columns, avg ~120 bytes with overhead).
_ESTIMATED_BYTES_PER_ROW = 120

# Error rate above this fraction triggers a warning.
_ERROR_RATE_WARNING_THRESHOLD = 0.10  # 10%


class DataIntegrityChecker:
    """
    Validates data pipeline integrity by querying D1 and Supabase.

    Both client references are passed in so the checker stays decoupled
    from application startup ordering.
    """

    def __init__(
        self,
        d1_client: Any,
        supabase: Any,
    ) -> None:
        self._d1 = d1_client
        self._supabase = supabase

    # ── Full daily check ────────────────────────────────────────────────

    async def run_daily_check(self) -> dict[str, Any]:
        """
        Run all integrity checks and return a consolidated report.

        The report dict has a top-level ``"status"`` key that is one of
        ``"healthy"``, ``"warning"``, or ``"critical"``.
        """
        report: dict[str, Any] = {
            "checked_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
            "status": "healthy",
            "checks": {},
        }

        worst = "healthy"

        # 1. Bar counts
        try:
            bar_report = await self.check_bar_counts()
            report["checks"]["bar_counts"] = bar_report
            if bar_report.get("status") == "critical":
                worst = "critical"
            elif bar_report.get("status") == "warning" and worst != "critical":
                worst = "warning"
        except Exception as exc:
            report["checks"]["bar_counts"] = {"status": "error", "error": str(exc)}
            worst = "critical"
            logger.error("integrity.bar_counts_error", error=str(exc))

        # 2. Gap detection
        try:
            gaps = await self.detect_gaps()
            gap_status = "healthy" if len(gaps) < 10 else "warning"
            if len(gaps) > 50:
                gap_status = "critical"
            report["checks"]["gaps"] = {
                "status": gap_status,
                "missing_tickers": gaps[:50],  # Cap output size.
                "missing_count": len(gaps),
            }
            if gap_status == "critical":
                worst = "critical"
            elif gap_status == "warning" and worst != "critical":
                worst = "warning"
        except Exception as exc:
            report["checks"]["gaps"] = {"status": "error", "error": str(exc)}
            worst = "critical"
            logger.error("integrity.gap_detection_error", error=str(exc))

        # 3. Stale snapshots
        try:
            stale_report = await self.check_stale_snapshots()
            report["checks"]["stale_snapshots"] = stale_report
            if stale_report.get("status") == "critical":
                worst = "critical"
            elif stale_report.get("status") == "warning" and worst != "critical":
                worst = "warning"
        except Exception as exc:
            report["checks"]["stale_snapshots"] = {"status": "error", "error": str(exc)}
            logger.error("integrity.stale_snapshots_error", error=str(exc))

        # 4. Storage estimate
        try:
            storage = await self.estimate_storage()
            report["checks"]["storage"] = storage
        except Exception as exc:
            report["checks"]["storage"] = {"status": "error", "error": str(exc)}
            logger.error("integrity.storage_error", error=str(exc))

        # 5. Error rate
        try:
            error_report = self.check_error_rate()
            report["checks"]["error_rate"] = error_report
            if error_report.get("status") == "critical":
                worst = "critical"
            elif error_report.get("status") == "warning" and worst != "critical":
                worst = "warning"
        except Exception as exc:
            report["checks"]["error_rate"] = {"status": "error", "error": str(exc)}
            logger.error("integrity.error_rate_error", error=str(exc))

        report["status"] = worst
        logger.info(
            "integrity.daily_check_complete",
            status=worst,
            checks=len(report["checks"]),
        )
        return report

    # ── Individual checks ───────────────────────────────────────────────

    async def check_bar_counts(
        self,
        expected_tickers: int | None = None,
    ) -> dict[str, Any]:
        """
        Verify today's bar count is within the expected range.

        Queries D1 for the count of rows with timestamps from today's
        trading session.
        """
        if expected_tickers is None:
            expected_tickers = _EXPECTED_TICKERS

        now_et = dt.datetime.now(tz=ET)
        today_open = dt.datetime.combine(now_et.date(), MARKET_OPEN, tzinfo=ET)
        today_close = dt.datetime.combine(now_et.date(), MARKET_CLOSE, tzinfo=ET)

        start_ts = int(today_open.timestamp())
        end_ts = int(today_close.timestamp())

        result = await self._d1.execute_sql(
            "SELECT COUNT(*) AS cnt FROM stock_bars WHERE timestamp >= ? AND timestamp <= ?",
            [start_ts, end_ts],
        )

        actual_count = 0
        if result.get("success"):
            try:
                rows = result.get("result", [{}])[0].get("results", [])
                if rows:
                    actual_count = rows[0].get("cnt", 0)
            except (IndexError, TypeError, KeyError):
                pass

        expected_count = expected_tickers * _BARS_PER_TICKER_PER_DAY
        lower = int(expected_count * (1 - _BAR_COUNT_TOLERANCE))
        upper = int(expected_count * (1 + _BAR_COUNT_TOLERANCE))

        if actual_count == 0 and is_market_open():
            status = "critical"
        elif actual_count < lower:
            status = "warning"
        elif actual_count > upper:
            status = "warning"
        else:
            status = "healthy"

        return {
            "status": status,
            "actual_count": actual_count,
            "expected_count": expected_count,
            "expected_range": [lower, upper],
            "date": now_et.date().isoformat(),
        }

    async def detect_gaps(self, lookback_hours: int = 8) -> list[str]:
        """
        Find tickers that have fewer bars than expected in the lookback period.

        Returns a list of ticker symbols with detected gaps.
        """
        cutoff_ts = int(
            (dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(hours=lookback_hours)).timestamp()
        )

        # Count bars per ticker since the cutoff.
        result = await self._d1.execute_sql(
            "SELECT ticker, COUNT(*) AS cnt "
            "FROM stock_bars "
            "WHERE timestamp >= ? "
            "GROUP BY ticker",
            [cutoff_ts],
        )

        if not result.get("success"):
            logger.warning("integrity.detect_gaps_query_failed")
            return []

        try:
            rows = result.get("result", [{}])[0].get("results", [])
        except (IndexError, TypeError):
            return []

        # Build a set of tickers that have data.
        tickers_with_data: dict[str, int] = {}
        for row in rows:
            tickers_with_data[row["ticker"]] = row["cnt"]

        # Expected bars in the lookback window (approximate).
        # 78 bars / 6.5 hours * lookback_hours, but cap at 78 for a single day.
        expected_bars = min(
            int((_BARS_PER_TICKER_PER_DAY / 6.5) * lookback_hours),
            _BARS_PER_TICKER_PER_DAY,
        )
        # Consider a ticker "gapped" if it has less than 50% of expected bars.
        threshold = max(1, expected_bars // 2)

        missing: list[str] = []
        for ticker in SP500_TICKERS:
            count = tickers_with_data.get(ticker, 0)
            if count < threshold:
                missing.append(ticker)

        return missing

    async def check_stale_snapshots(self) -> dict[str, Any]:
        """
        Check whether analysis snapshots are reasonably fresh.

        Only meaningful during market hours — outside of trading this
        always returns ``"healthy"``.
        """
        if not is_market_open():
            return {
                "status": "healthy",
                "note": "Market is closed; staleness check skipped.",
            }

        snapshots = self._supabase.get_analysis_snapshots(limit=5)
        if not snapshots:
            return {
                "status": "warning",
                "note": "No analysis snapshots found.",
            }

        now = dt.datetime.now(tz=dt.timezone.utc)
        stale_count = 0
        for snap in snapshots:
            updated = snap.get("updated_at") or snap.get("created_at")
            if not updated:
                stale_count += 1
                continue
            try:
                updated_dt = dt.datetime.fromisoformat(updated)
                if updated_dt.tzinfo is None:
                    updated_dt = updated_dt.replace(tzinfo=dt.timezone.utc)
                age_minutes = (now - updated_dt).total_seconds() / 60
                if age_minutes > _SNAPSHOT_STALE_MINUTES:
                    stale_count += 1
            except (ValueError, TypeError):
                stale_count += 1

        total = len(snapshots)
        if stale_count == 0:
            status = "healthy"
        elif stale_count < total:
            status = "warning"
        else:
            status = "critical"

        return {
            "status": status,
            "stale_count": stale_count,
            "checked_count": total,
            "stale_threshold_minutes": _SNAPSHOT_STALE_MINUTES,
        }

    async def estimate_storage(self) -> dict[str, Any]:
        """
        Estimate D1 storage usage based on row counts.

        D1 does not expose a direct "database size" metric, so we
        approximate from total rows * average row size.
        """
        result = await self._d1.execute_sql(
            "SELECT "
            "  (SELECT COUNT(*) FROM stock_bars) AS bar_rows, "
            "  (SELECT COUNT(*) FROM analysis_results) AS analysis_rows"
        )

        bar_rows = 0
        analysis_rows = 0
        if result.get("success"):
            try:
                rows = result.get("result", [{}])[0].get("results", [])
                if rows:
                    bar_rows = rows[0].get("bar_rows", 0)
                    analysis_rows = rows[0].get("analysis_rows", 0)
            except (IndexError, TypeError, KeyError):
                pass

        total_rows = bar_rows + analysis_rows
        estimated_mb = round((total_rows * _ESTIMATED_BYTES_PER_ROW) / (1024 * 1024), 2)

        # D1 free tier is 500 MB.
        status = "healthy"
        if estimated_mb > 400:
            status = "warning"
        if estimated_mb > 475:
            status = "critical"

        return {
            "status": status,
            "bar_rows": bar_rows,
            "analysis_rows": analysis_rows,
            "total_rows": total_rows,
            "estimated_mb": estimated_mb,
            "d1_limit_mb": 500,
        }

    def check_error_rate(self) -> dict[str, Any]:
        """
        Compare errors_today against signals_today from the bot status.

        A high error rate suggests pipeline instability.
        """
        bot_status = self._supabase.get_bot_status()
        errors = bot_status.get("errors_today", 0)
        signals = bot_status.get("signals_today", 0)
        total_events = errors + signals

        if total_events == 0:
            return {
                "status": "healthy",
                "error_rate": 0.0,
                "errors_today": errors,
                "signals_today": signals,
                "note": "No events recorded today.",
            }

        error_rate = errors / total_events

        if error_rate >= 0.5:
            status = "critical"
        elif error_rate >= _ERROR_RATE_WARNING_THRESHOLD:
            status = "warning"
        else:
            status = "healthy"

        return {
            "status": status,
            "error_rate": round(error_rate, 4),
            "errors_today": errors,
            "signals_today": signals,
        }
