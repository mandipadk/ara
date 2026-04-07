"""
Async client for the Cloudflare D1 REST API.

D1 is used exclusively for time-series bar data and analysis results.
All writes go through the REST endpoint so we do not need a WebSocket
driver — just plain ``httpx`` calls.

REST endpoint pattern::

    POST https://api.cloudflare.com/client/v4/accounts/{account_id}/d1/database/{database_id}/query
"""

from __future__ import annotations

import datetime as dt
import math
from typing import Any

import httpx
import pandas as pd
import structlog

from app.core.config import Settings

logger = structlog.get_logger(__name__)

# D1 REST API limits ~100 KB per request, so we batch inserts.
_INSERT_BATCH_SIZE = 50


class D1Client:
    """
    Async wrapper around the Cloudflare D1 HTTP API.

    All public methods are ``async``; they use a shared ``httpx.AsyncClient``
    that is created lazily and reused for connection pooling.
    """

    def __init__(self, settings: Settings) -> None:
        self._account_id = settings.CF_ACCOUNT_ID
        self._database_id = settings.CF_D1_DATABASE_ID
        self._api_token = settings.CF_API_TOKEN.get_secret_value()
        self._base_url = (
            f"https://api.cloudflare.com/client/v4/accounts/"
            f"{self._account_id}/d1/database/{self._database_id}/query"
        )
        self._http: httpx.AsyncClient | None = None

    # ── lifecycle ────────────────────────────────────────────────────────

    async def _client(self) -> httpx.AsyncClient:
        """Return (and lazily create) the shared HTTP client."""
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers={
                    "Authorization": f"Bearer {self._api_token}",
                    "Content-Type": "application/json",
                },
            )
        return self._http

    async def close(self) -> None:
        """Gracefully close the underlying HTTP client."""
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    # ── low-level ────────────────────────────────────────────────────────

    async def execute_sql(
        self,
        sql: str,
        params: list[Any] | None = None,
    ) -> dict[str, Any]:
        """
        Execute a single SQL statement against D1.

        Returns the raw JSON response body from Cloudflare.
        """
        client = await self._client()
        payload: dict[str, Any] = {"sql": sql}
        if params:
            payload["params"] = params

        try:
            resp = await client.post(self._base_url, json=payload)
            resp.raise_for_status()
            body = resp.json()

            if not body.get("success"):
                errors = body.get("errors", [])
                logger.error("d1.execute_sql_failed", errors=errors, sql=sql[:200])
                return {"success": False, "errors": errors}

            return body
        except httpx.HTTPStatusError as exc:
            logger.error(
                "d1.http_error",
                status=exc.response.status_code,
                body=exc.response.text[:500],
            )
            return {"success": False, "errors": [str(exc)]}
        except httpx.RequestError as exc:
            logger.error("d1.request_error", error=str(exc))
            return {"success": False, "errors": [str(exc)]}

    # ── bar data ─────────────────────────────────────────────────────────

    async def batch_insert_bars(self, bars: pd.DataFrame) -> int:
        """
        Insert rows from a bars DataFrame into the ``stock_bars`` table.

        Expected columns: ticker, timestamp, open, high, low, close, volume, vwap.

        Returns the number of rows successfully inserted.
        """
        if bars.empty:
            return 0

        inserted = 0
        records = bars.to_dict("records")

        for start in range(0, len(records), _INSERT_BATCH_SIZE):
            batch = records[start : start + _INSERT_BATCH_SIZE]
            placeholders: list[str] = []
            params: list[Any] = []

            for row in batch:
                placeholders.append("(?, ?, ?, ?, ?, ?, ?, ?)")
                params.extend([
                    row["ticker"],
                    int(row["timestamp"]),
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    int(row["volume"]),
                    float(row.get("vwap", 0.0)),
                ])

            sql = (
                "INSERT OR REPLACE INTO stock_bars "
                "(ticker, timestamp, open, high, low, close, volume, vwap) "
                f"VALUES {', '.join(placeholders)}"
            )

            result = await self.execute_sql(sql, params)
            if result.get("success"):
                inserted += len(batch)
            else:
                logger.warning(
                    "d1.batch_insert_bars_partial_fail",
                    batch_start=start,
                    batch_size=len(batch),
                )

        logger.info("d1.batch_insert_bars", total_inserted=inserted, total_rows=len(records))
        return inserted

    async def batch_insert_analysis(self, results: pd.DataFrame) -> int:
        """
        Insert analysis results into the ``analysis_results`` table.

        Expected columns at minimum: ``ticker``, ``timestamp``,
        ``composite_score``.  Additional indicator and z-score columns are
        stored when available so that the dashboard can render historical
        analysis data.

        Returns the number of rows inserted.
        """
        if results.empty:
            return 0

        # Column mapping:  DataFrame column → D1 column.  Extras are
        # silently ignored if not present in the DataFrame.
        _ANALYSIS_COLS = [
            "ticker",
            "timestamp",
            "composite_score",
            "confidence",
            "signal",
        ]

        inserted = 0
        records = results.to_dict("records")

        for start in range(0, len(records), _INSERT_BATCH_SIZE):
            batch = records[start : start + _INSERT_BATCH_SIZE]
            placeholders: list[str] = []
            params: list[Any] = []

            for row in batch:
                placeholders.append("(?, ?, ?, ?, ?)")
                params.extend([
                    row["ticker"],
                    int(row.get("timestamp", 0)),
                    float(row.get("composite_score", 0.0)),
                    float(row.get("confidence", 0.0)),
                    str(row.get("signal", "hold")),
                ])

            sql = (
                "INSERT OR REPLACE INTO analysis_results "
                "(ticker, ts, composite_score, confidence, signal) "
                f"VALUES {', '.join(placeholders)}"
            )

            result = await self.execute_sql(sql, params)
            if result.get("success"):
                inserted += len(batch)

        logger.info("d1.batch_insert_analysis", total_inserted=inserted)
        return inserted

    # ── queries ──────────────────────────────────────────────────────────

    async def query_bars(
        self,
        ticker: str,
        start_ts: int,
        end_ts: int,
    ) -> list[dict[str, Any]]:
        """Return bars for *ticker* between two UNIX timestamps (inclusive)."""
        sql = (
            "SELECT ticker, timestamp, open, high, low, close, volume, vwap "
            "FROM stock_bars "
            "WHERE ticker = ? AND timestamp >= ? AND timestamp <= ? "
            "ORDER BY timestamp ASC"
        )
        result = await self.execute_sql(sql, [ticker, start_ts, end_ts])
        return _extract_rows(result)

    async def query_latest_bars(self, tickers: list[str]) -> list[dict[str, Any]]:
        """Return the most recent bar for each ticker in *tickers*."""
        if not tickers:
            return []

        # Build IN clause with parameterised placeholders.
        placeholders = ", ".join("?" for _ in tickers)
        sql = (
            "SELECT b.ticker, b.timestamp, b.open, b.high, b.low, "
            "       b.close, b.volume, b.vwap "
            "FROM stock_bars b "
            "INNER JOIN ("
            "  SELECT ticker, MAX(timestamp) AS max_ts "
            "  FROM stock_bars "
            f"  WHERE ticker IN ({placeholders}) "
            "  GROUP BY ticker"
            ") latest ON b.ticker = latest.ticker AND b.timestamp = latest.max_ts"
        )
        result = await self.execute_sql(sql, list(tickers))
        return _extract_rows(result)

    # ── maintenance ──────────────────────────────────────────────────────

    async def prune_old_data(self, days: int = 30) -> int:
        """
        Delete bar data older than *days* days.

        Returns the number of rows deleted (approximate — D1 may not report
        the exact count in all cases).
        """
        cutoff_ts = int(
            (dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=days)).timestamp()
        )
        sql = "DELETE FROM stock_bars WHERE timestamp < ?"
        result = await self.execute_sql(sql, [cutoff_ts])
        deleted = 0
        if result.get("success"):
            try:
                meta = result.get("result", [{}])[0].get("meta", {})
                deleted = meta.get("changes", 0)
            except (IndexError, AttributeError):
                pass
        logger.info("d1.prune_old_data", cutoff_days=days, deleted=deleted)
        return deleted

    async def health_check(self) -> bool:
        """Return *True* if D1 is reachable and responding."""
        result = await self.execute_sql("SELECT 1 AS ok")
        return result.get("success", False)


# ── helpers ──────────────────────────────────────────────────────────────────


def _extract_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull the row list out of a D1 REST response."""
    try:
        first = result.get("result", [{}])[0]
        return first.get("results", [])
    except (IndexError, TypeError):
        return []
