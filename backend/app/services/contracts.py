"""
Government contract service — Phase 4 alpha signal.

Fetches government contract awards from USASpending.gov, resolves
recipients to stock tickers via the curated entity map, scores
contract impact, and maintains rolling momentum metrics.

Research indicates government contracts take up to 7 months to be
fully priced in, with annualized alphas of 3.4–7.1%.  This service
surfaces that edge as a cross-sectional z-score (``contract_z``)
that feeds into the composite scoring engine.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import math
import re
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import structlog

from app.core.config import Settings
from app.services.d1_client import D1Client
from app.services.email import EmailService

logger = structlog.get_logger(__name__)

# ── Constants ───────────────────────────────────────────────────────────────

_USASPENDING_SEARCH_URL = (
    "https://api.usaspending.gov/api/v2/search/spending_by_award/"
)

# Minimum contract amount to bother tracking (USD).
_MIN_CONTRACT_AMOUNT = 1_000_000.0

# Maximum results per page from the USASpending API.
_PAGE_SIZE = 100

# Delay between paginated API calls to be rate-respectful.
_API_DELAY_SECONDS = 1.0

# Default path to the entity map JSON (relative to project root).
_DEFAULT_ENTITY_MAP_PATH = Path(__file__).resolve().parents[3] / "data" / "entity_map.json"

# Suffixes stripped during fuzzy name matching.
_STRIP_SUFFIXES = re.compile(
    r"\b(LLC|INC|CORP|CORPORATION|COMPANY|CO|LTD|LP|LLP|PLC|GROUP|HOLDINGS?"
    r"|INTERNATIONAL|ENTERPRISES?|SOLUTIONS?|SERVICES?|TECHNOLOGIES|TECH)\b",
    re.IGNORECASE,
)

# Agency importance scores (higher = more market-moving).
_AGENCY_SCORES: dict[str, float] = {
    "DEPARTMENT OF DEFENSE": 1.0,
    "DOD": 1.0,
    "DEPT OF DEFENSE": 1.0,
    "DEPARTMENT OF ENERGY": 0.9,
    "DOE": 0.9,
    "NATIONAL AERONAUTICS AND SPACE ADMINISTRATION": 0.9,
    "NASA": 0.9,
    "DEPARTMENT OF HOMELAND SECURITY": 0.8,
    "DHS": 0.8,
    "DEPARTMENT OF HEALTH AND HUMAN SERVICES": 0.7,
    "HHS": 0.7,
}
_DEFAULT_AGENCY_SCORE = 0.5

# Scoring weights for contract impact.
_WEIGHT_SIZE = 0.40
_WEIGHT_AGENCY = 0.30
_WEIGHT_SURPRISE = 0.30

# Alert thresholds.
_ALERT_SCORE_THRESHOLD = 0.7
_ALERT_AMOUNT_THRESHOLD = 50_000_000.0

# Momentum windows (days).
_MOMENTUM_WINDOWS = (30, 60, 90)

# Typical contract size per agency for log-scaled size scoring (USD).
# Approximate median award sizes used for normalization.
_TYPICAL_AGENCY_SIZE: dict[str, float] = {
    "DEPARTMENT OF DEFENSE": 50_000_000.0,
    "DEPARTMENT OF ENERGY": 30_000_000.0,
    "NATIONAL AERONAUTICS AND SPACE ADMINISTRATION": 25_000_000.0,
    "DEPARTMENT OF HEALTH AND HUMAN SERVICES": 20_000_000.0,
    "DEPARTMENT OF HOMELAND SECURITY": 15_000_000.0,
}
_DEFAULT_TYPICAL_SIZE = 10_000_000.0


# ── Helpers ─────────────────────────────────────────────────────────────────


def _extract_d1_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull the row list out of a D1 REST response."""
    try:
        first = result.get("result", [{}])[0]
        return first.get("results", [])
    except (IndexError, TypeError):
        return []


def _normalize_name(name: str) -> str:
    """
    Normalize a company name for fuzzy matching.

    Uppercases, strips common suffixes (LLC, INC, CORP, etc.),
    collapses whitespace, and removes non-alphanumeric characters
    except spaces.
    """
    name = name.upper().strip()
    name = _STRIP_SUFFIXES.sub("", name)
    name = re.sub(r"[^A-Z0-9 ]", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


# ── Service ─────────────────────────────────────────────────────────────────


class ContractService:
    """
    Fetches government contract awards from USASpending.gov, resolves
    recipients to stock tickers via entity mapping, scores contract impact,
    and maintains rolling momentum metrics.

    Parameters
    ----------
    settings:
        Application settings (used for future config overrides).
    d1_client:
        Cloudflare D1 client for persisting contract data and momentum.
    email_service:
        Email service for sending significant-contract alerts.
    entity_map_path:
        Override path to the entity map JSON.  Defaults to
        ``data/entity_map.json`` at the project root.
    """

    def __init__(
        self,
        settings: Settings,
        d1_client: D1Client,
        email_service: EmailService,
        entity_map_path: Path | None = None,
    ) -> None:
        self._settings = settings
        self._d1 = d1_client
        self._email = email_service

        # Load entity map.
        self._entity_map_path = entity_map_path or _DEFAULT_ENTITY_MAP_PATH
        self._name_to_ticker: dict[str, str] = {}
        self._duns_to_ticker: dict[str, str] = {}
        self._subsidiary_to_ticker: dict[str, str] = {}
        self._normalized_names: dict[str, str] = {}  # normalized → ticker
        self._load_entity_map()

        # HTTP client created lazily.
        self._http: httpx.AsyncClient | None = None

    # ── Lifecycle ───────────────────────────────────────────────────────

    async def _client(self) -> httpx.AsyncClient:
        """Return (and lazily create) the shared HTTP client."""
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                timeout=httpx.Timeout(30.0, connect=10.0),
                headers={
                    "Content-Type": "application/json",
                },
            )
        return self._http

    async def close(self) -> None:
        """Gracefully close the HTTP client."""
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    # ── Entity map loading ──────────────────────────────────────────────

    def _load_entity_map(self) -> None:
        """
        Load the entity map from the JSON file on disk.

        Populates three lookup dicts: name→ticker, DUNS→ticker,
        subsidiary→ticker, plus a normalized-name index for fuzzy matching.
        """
        try:
            with open(self._entity_map_path, "r") as f:
                data = json.load(f)

            # Direct company name mappings.
            mappings: dict[str, str] = data.get("mappings", {})
            for name, ticker in mappings.items():
                if ticker == "PRIVATE":
                    continue
                self._name_to_ticker[name.upper().strip()] = ticker

            # DUNS number mappings.
            duns_map: dict[str, str] = data.get("duns_to_ticker", {})
            for duns, ticker in duns_map.items():
                if duns.startswith("_"):
                    continue
                self._duns_to_ticker[duns.strip()] = ticker

            # Subsidiary mappings.
            sub_map: dict[str, str] = data.get("subsidiary_to_parent", {})
            for sub_name, ticker in sub_map.items():
                if sub_name.startswith("_"):
                    continue
                self._subsidiary_to_ticker[sub_name.upper().strip()] = ticker

            # Build normalized name index for fuzzy matching.
            all_names: dict[str, str] = {}
            all_names.update(self._name_to_ticker)
            all_names.update(self._subsidiary_to_ticker)
            for name, ticker in all_names.items():
                normalized = _normalize_name(name)
                if normalized:
                    self._normalized_names[normalized] = ticker

            logger.info(
                "contracts.entity_map_loaded",
                names=len(self._name_to_ticker),
                duns=len(self._duns_to_ticker),
                subsidiaries=len(self._subsidiary_to_ticker),
                fuzzy_entries=len(self._normalized_names),
                path=str(self._entity_map_path),
            )
        except FileNotFoundError:
            logger.error(
                "contracts.entity_map_not_found",
                path=str(self._entity_map_path),
            )
        except (json.JSONDecodeError, KeyError) as exc:
            logger.error(
                "contracts.entity_map_parse_error",
                error=str(exc),
                path=str(self._entity_map_path),
            )

    # ── Entity resolution ───────────────────────────────────────────────

    def resolve_entity(
        self,
        recipient_name: str,
        recipient_duns: str | None = None,
    ) -> str | None:
        """
        Resolve a contract recipient to a stock ticker.

        Matching order:
        1. Exact company name match
        2. DUNS number lookup
        3. Subsidiary map match
        4. Fuzzy match (normalized name contains a known contractor name)

        Returns the ticker string or ``None`` if no match is found.
        Unmatched entities are logged for future curation.
        """
        name_upper = recipient_name.upper().strip()

        # 1. Exact name match.
        ticker = self._name_to_ticker.get(name_upper)
        if ticker:
            return ticker

        # 2. DUNS number lookup.
        if recipient_duns:
            duns_clean = recipient_duns.strip()
            ticker = self._duns_to_ticker.get(duns_clean)
            if ticker:
                return ticker

        # 3. Subsidiary map match.
        ticker = self._subsidiary_to_ticker.get(name_upper)
        if ticker:
            return ticker

        # 4. Fuzzy match: normalize and check containment.
        normalized_input = _normalize_name(recipient_name)
        if normalized_input:
            # First try exact normalized match.
            ticker = self._normalized_names.get(normalized_input)
            if ticker:
                return ticker

            # Then try containment: does the input contain a known name?
            for known_name, known_ticker in self._normalized_names.items():
                if len(known_name) >= 4 and known_name in normalized_input:
                    return known_ticker

        # No match found — log for future curation.
        logger.info(
            "contracts.entity_unmatched",
            recipient_name=recipient_name,
            recipient_duns=recipient_duns,
        )
        return None

    # ── USASpending.gov API ─────────────────────────────────────────────

    async def fetch_recent_contracts(
        self,
        lookback_days: int = 1,
    ) -> list[dict[str, Any]]:
        """
        Fetch recent contract awards from USASpending.gov.

        Parameters
        ----------
        lookback_days:
            Number of days to look back for new awards (default 1 for
            daily pulls).

        Returns
        -------
        list[dict[str, Any]]
            Normalized contract dicts with keys: ``award_id``,
            ``recipient_name``, ``recipient_duns``, ``amount``,
            ``award_date``, ``agency``, ``description``.
        """
        now = dt.datetime.now(tz=dt.timezone.utc)
        start_date = (now - dt.timedelta(days=lookback_days)).strftime("%Y-%m-%d")
        end_date = now.strftime("%Y-%m-%d")

        all_contracts: list[dict[str, Any]] = []
        page = 1

        client = await self._client()

        while True:
            payload = {
                "filters": {
                    "time_period": [
                        {
                            "start_date": start_date,
                            "end_date": end_date,
                        }
                    ],
                    "award_type_codes": ["A", "B", "C", "D"],  # Contracts only
                    "award_amounts": [
                        {
                            "lower_bound": _MIN_CONTRACT_AMOUNT,
                        }
                    ],
                },
                "fields": [
                    "Award ID",
                    "Recipient Name",
                    "Recipient DUNS Number",
                    "Award Amount",
                    "Start Date",
                    "Awarding Agency",
                    "Description",
                ],
                "page": page,
                "limit": _PAGE_SIZE,
                "sort": "Award Amount",
                "order": "desc",
            }

            try:
                resp = await client.post(_USASPENDING_SEARCH_URL, json=payload)
                resp.raise_for_status()
                data = resp.json()
            except httpx.HTTPStatusError as exc:
                logger.error(
                    "contracts.usaspending_http_error",
                    status=exc.response.status_code,
                    body=exc.response.text[:500],
                    page=page,
                )
                break
            except httpx.RequestError as exc:
                logger.error(
                    "contracts.usaspending_request_error",
                    error=str(exc),
                    page=page,
                )
                break

            results = data.get("results", [])
            if not results:
                break

            for row in results:
                contract = self._normalize_contract(row)
                if contract:
                    all_contracts.append(contract)

            # Check if there are more pages.
            has_next = data.get("page_metadata", {}).get("hasNext", False)
            if not has_next:
                break

            page += 1

            # Rate-respectful delay between pages.
            await asyncio.sleep(_API_DELAY_SECONDS)

        logger.info(
            "contracts.fetch_complete",
            contracts_fetched=len(all_contracts),
            pages_fetched=page,
            lookback_days=lookback_days,
        )
        return all_contracts

    @staticmethod
    def _normalize_contract(row: dict[str, Any]) -> dict[str, Any] | None:
        """
        Normalize a raw USASpending result row into a contract dict.

        Returns ``None`` if required fields are missing or amount is below
        the threshold.
        """
        try:
            amount = float(row.get("Award Amount", 0))
        except (ValueError, TypeError):
            return None

        if amount < _MIN_CONTRACT_AMOUNT:
            return None

        recipient_name = row.get("Recipient Name", "").strip()
        if not recipient_name:
            return None

        return {
            "award_id": str(row.get("Award ID", "")).strip(),
            "recipient_name": recipient_name,
            "recipient_duns": str(row.get("Recipient DUNS Number", "")).strip() or None,
            "amount": amount,
            "award_date": str(row.get("Start Date", "")).strip(),
            "agency": str(row.get("Awarding Agency", "")).strip(),
            "description": str(row.get("Description", "")).strip()[:500],
        }

    # ── Contract scoring ────────────────────────────────────────────────

    def score_contract(
        self,
        contract: dict[str, Any],
        ticker: str,
        ticker_agency_history: dict[str, set[str]] | None = None,
    ) -> dict[str, float]:
        """
        Score a single contract's potential market impact.

        Parameters
        ----------
        contract:
            Normalized contract dict from ``fetch_recent_contracts``.
        ticker:
            Resolved stock ticker for the recipient.
        ticker_agency_history:
            Optional dict mapping ticker → set of agencies they have
            previously won contracts from.  Used to compute the surprise
            score.

        Returns
        -------
        dict[str, float]
            Keys: ``size_score``, ``agency_score``, ``surprise_score``,
            ``total_score`` (all in 0–1 range).
        """
        amount = contract.get("amount", 0.0)
        agency = contract.get("agency", "").upper().strip()

        # ── Size score (log-scaled relative to agency typical size) ──
        typical = _TYPICAL_AGENCY_SIZE.get(agency, _DEFAULT_TYPICAL_SIZE)
        if amount > 0 and typical > 0:
            # log ratio: amount / typical.  1.0 means typical-sized.
            # Map to 0-1 using sigmoid-like scaling.
            ratio = math.log10(amount / typical)
            # Clamp ratio to [-2, 2], then map to [0, 1].
            ratio_clamped = max(-2.0, min(2.0, ratio))
            size_score = (ratio_clamped + 2.0) / 4.0
        else:
            size_score = 0.0

        # ── Agency score ──
        agency_score = _AGENCY_SCORES.get(agency, _DEFAULT_AGENCY_SCORE)

        # ── Surprise score ──
        # Is this company a new entrant to this agency?
        surprise_score = 0.5  # Default: neutral
        if ticker_agency_history is not None:
            prior_agencies = ticker_agency_history.get(ticker, set())
            if agency and agency not in prior_agencies:
                surprise_score = 1.0  # New agency relationship
            elif agency and agency in prior_agencies:
                surprise_score = 0.2  # Known relationship — less surprising

        # ── Total score (weighted combination) ──
        total_score = (
            _WEIGHT_SIZE * size_score
            + _WEIGHT_AGENCY * agency_score
            + _WEIGHT_SURPRISE * surprise_score
        )
        # Normalize to 0–1 (already bounded given input ranges).
        total_score = max(0.0, min(1.0, total_score))

        return {
            "size_score": round(size_score, 4),
            "agency_score": round(agency_score, 4),
            "surprise_score": round(surprise_score, 4),
            "total_score": round(total_score, 4),
        }

    # ── Momentum computation ────────────────────────────────────────────

    async def compute_momentum(
        self,
        tickers: list[str],
    ) -> list[dict[str, Any]]:
        """
        Compute contract momentum metrics for the given tickers.

        For each ticker, counts contracts and total value in 30/60/90 day
        windows, then computes a velocity (rate of change in contract wins
        between the 30-day and 60-day windows).

        Returns a list of momentum dicts suitable for upserting into D1.
        """
        if not tickers:
            return []

        now = dt.datetime.now(tz=dt.timezone.utc)
        momentum_results: list[dict[str, Any]] = []

        for ticker in tickers:
            windows: dict[int, dict[str, float]] = {}

            for window in _MOMENTUM_WINDOWS:
                cutoff = (now - dt.timedelta(days=window)).strftime("%Y-%m-%d")
                sql = (
                    "SELECT COUNT(*) AS contract_count, "
                    "       COALESCE(SUM(amount), 0) AS total_value "
                    "FROM gov_contracts "
                    "WHERE ticker = ? AND award_date >= ?"
                )
                result = await self._d1.execute_sql(sql, [ticker, cutoff])
                rows = _extract_d1_rows(result)

                if rows:
                    row = rows[0]
                    windows[window] = {
                        "count": float(row.get("contract_count", 0)),
                        "value": float(row.get("total_value", 0)),
                    }
                else:
                    windows[window] = {"count": 0.0, "value": 0.0}

            # Velocity: acceleration of contract wins.
            # (30-day count / 30) - (60-day count / 60) gives the change
            # in per-day win rate.
            count_30 = windows.get(30, {}).get("count", 0.0)
            count_60 = windows.get(60, {}).get("count", 0.0)
            count_90 = windows.get(90, {}).get("count", 0.0)
            value_30 = windows.get(30, {}).get("value", 0.0)
            value_60 = windows.get(60, {}).get("value", 0.0)
            value_90 = windows.get(90, {}).get("value", 0.0)

            rate_30 = count_30 / 30.0 if count_30 > 0 else 0.0
            rate_60 = count_60 / 60.0 if count_60 > 0 else 0.0
            velocity = rate_30 - rate_60

            momentum_results.append({
                "ticker": ticker,
                "count_30d": int(count_30),
                "count_60d": int(count_60),
                "count_90d": int(count_90),
                "value_30d": round(value_30, 2),
                "value_60d": round(value_60, 2),
                "value_90d": round(value_90, 2),
                "velocity": round(velocity, 6),
                "updated_at": now.isoformat(),
            })

        logger.info(
            "contracts.momentum_computed",
            tickers=len(momentum_results),
        )
        return momentum_results

    # ── D1 persistence ──────────────────────────────────────────────────

    async def _insert_contracts(self, contracts: list[dict[str, Any]]) -> int:
        """
        Insert contract records into the ``gov_contracts`` D1 table.

        Returns the number of rows inserted.
        """
        if not contracts:
            return 0

        inserted = 0
        batch_size = 25  # D1 payload size limit

        for start in range(0, len(contracts), batch_size):
            batch = contracts[start : start + batch_size]
            placeholders: list[str] = []
            params: list[Any] = []

            for c in batch:
                placeholders.append("(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
                params.extend([
                    c.get("award_id", ""),
                    c.get("ticker", ""),
                    c.get("recipient_name", ""),
                    c.get("recipient_duns"),
                    float(c.get("amount", 0)),
                    c.get("award_date", ""),
                    c.get("agency", ""),
                    c.get("description", ""),
                    float(c.get("total_score", 0)),
                    float(c.get("size_score", 0)),
                    float(c.get("agency_score", 0)),
                ])

            sql = (
                "INSERT OR REPLACE INTO gov_contracts "
                "(award_id, ticker, recipient_name, recipient_duns, amount, "
                " award_date, agency, description, total_score, size_score, "
                " agency_score) "
                f"VALUES {', '.join(placeholders)}"
            )

            result = await self._d1.execute_sql(sql, params)
            if result.get("success"):
                inserted += len(batch)
            else:
                logger.warning(
                    "contracts.insert_partial_fail",
                    batch_start=start,
                    batch_size=len(batch),
                )

        logger.info("contracts.insert_complete", total_inserted=inserted)
        return inserted

    async def _upsert_momentum(self, momentum: list[dict[str, Any]]) -> int:
        """
        Upsert momentum records into the ``contract_momentum`` D1 table.

        Returns the number of rows upserted.
        """
        if not momentum:
            return 0

        upserted = 0

        for m in momentum:
            sql = (
                "INSERT OR REPLACE INTO contract_momentum "
                "(ticker, count_30d, count_60d, count_90d, "
                " value_30d, value_60d, value_90d, velocity, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
            )
            params = [
                m["ticker"],
                m["count_30d"],
                m["count_60d"],
                m["count_90d"],
                m["value_30d"],
                m["value_60d"],
                m["value_90d"],
                m["velocity"],
                m["updated_at"],
            ]

            result = await self._d1.execute_sql(sql, params)
            if result.get("success"):
                upserted += 1

        logger.info("contracts.momentum_upserted", total=upserted)
        return upserted

    async def query_contracts(
        self,
        ticker: str | None = None,
        agency: str | None = None,
        min_amount: float | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Query contracts from D1 with optional filters.

        Returns a list of contract dicts.
        """
        conditions: list[str] = []
        params: list[Any] = []

        if ticker:
            conditions.append("ticker = ?")
            params.append(ticker.upper())

        if agency:
            conditions.append("agency LIKE ?")
            params.append(f"%{agency.upper()}%")

        if min_amount is not None:
            conditions.append("amount >= ?")
            params.append(min_amount)

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        sql = (
            f"SELECT * FROM gov_contracts {where_clause} "
            f"ORDER BY award_date DESC, amount DESC LIMIT ?"
        )
        params.append(limit)

        result = await self._d1.execute_sql(sql, params)
        return _extract_d1_rows(result)

    async def query_momentum(
        self,
        ticker: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Query contract momentum from D1 with optional ticker filter.

        Returns a list of momentum dicts.
        """
        if ticker:
            sql = (
                "SELECT * FROM contract_momentum "
                "WHERE ticker = ? "
                "ORDER BY velocity DESC LIMIT ?"
            )
            params: list[Any] = [ticker.upper(), limit]
        else:
            sql = (
                "SELECT * FROM contract_momentum "
                "ORDER BY velocity DESC LIMIT ?"
            )
            params = [limit]

        result = await self._d1.execute_sql(sql, params)
        return _extract_d1_rows(result)

    async def query_leaders(
        self,
        days: int = 30,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        """
        Return the top companies by contract wins in the given period.

        Sorted by total contract value descending.
        """
        cutoff = (
            dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=days)
        ).strftime("%Y-%m-%d")

        sql = (
            "SELECT ticker, "
            "       COUNT(*) AS contract_count, "
            "       SUM(amount) AS total_value, "
            "       AVG(total_score) AS avg_score, "
            "       MAX(award_date) AS latest_award "
            "FROM gov_contracts "
            "WHERE award_date >= ? AND ticker IS NOT NULL AND ticker != '' "
            "GROUP BY ticker "
            "ORDER BY total_value DESC "
            "LIMIT ?"
        )
        result = await self._d1.execute_sql(sql, [cutoff, limit])
        return _extract_d1_rows(result)

    # ── Full daily pipeline ─────────────────────────────────────────────

    async def run_daily_fetch(self) -> dict[str, Any]:
        """
        Execute the full daily contract pipeline.

        Steps:
        1. Fetch new contracts from USASpending.gov (last 24h)
        2. Resolve entities to tickers
        3. Score each contract
        4. Insert new contracts into D1 ``gov_contracts`` table
        5. Recompute momentum for affected tickers
        6. Send email alerts for significant contracts
        7. Return summary dict

        Returns
        -------
        dict[str, Any]
            Pipeline execution summary with counts and any errors.
        """
        summary: dict[str, Any] = {
            "contracts_fetched": 0,
            "contracts_resolved": 0,
            "contracts_stored": 0,
            "momentum_updated": 0,
            "alerts_sent": 0,
            "errors": [],
        }

        try:
            # 1. Fetch new contracts.
            raw_contracts = await self.fetch_recent_contracts(lookback_days=1)
            summary["contracts_fetched"] = len(raw_contracts)

            if not raw_contracts:
                logger.info("contracts.daily_fetch_no_contracts")
                return summary

            # Build agency history for surprise scoring.
            agency_history = await self._build_agency_history()

            # 2 & 3. Resolve entities and score.
            enriched_contracts: list[dict[str, Any]] = []
            affected_tickers: set[str] = set()

            for contract in raw_contracts:
                ticker = self.resolve_entity(
                    recipient_name=contract["recipient_name"],
                    recipient_duns=contract.get("recipient_duns"),
                )
                if not ticker:
                    continue

                scores = self.score_contract(
                    contract=contract,
                    ticker=ticker,
                    ticker_agency_history=agency_history,
                )

                enriched = {**contract, "ticker": ticker, **scores}
                enriched_contracts.append(enriched)
                affected_tickers.add(ticker)

            summary["contracts_resolved"] = len(enriched_contracts)

            # 4. Insert into D1.
            if enriched_contracts:
                stored = await self._insert_contracts(enriched_contracts)
                summary["contracts_stored"] = stored

            # 5. Recompute momentum for affected tickers.
            if affected_tickers:
                momentum = await self.compute_momentum(list(affected_tickers))
                upserted = await self._upsert_momentum(momentum)
                summary["momentum_updated"] = upserted

            # 6. Send alerts for significant contracts.
            alerts_sent = 0
            for contract in enriched_contracts:
                score = contract.get("total_score", 0)
                amount = contract.get("amount", 0)
                if score > _ALERT_SCORE_THRESHOLD and amount > _ALERT_AMOUNT_THRESHOLD:
                    self._send_contract_alert(contract)
                    alerts_sent += 1
            summary["alerts_sent"] = alerts_sent

            logger.info(
                "contracts.daily_fetch_complete",
                fetched=summary["contracts_fetched"],
                resolved=summary["contracts_resolved"],
                stored=summary["contracts_stored"],
                momentum=summary["momentum_updated"],
                alerts=summary["alerts_sent"],
            )

        except Exception as exc:
            logger.error(
                "contracts.daily_fetch_error",
                error=str(exc),
                exc_info=True,
            )
            summary["errors"].append(str(exc))

        return summary

    async def _build_agency_history(self) -> dict[str, set[str]]:
        """
        Query D1 for each ticker's previously-seen agencies.

        Used for computing the surprise score.
        """
        sql = (
            "SELECT DISTINCT ticker, UPPER(agency) AS agency "
            "FROM gov_contracts "
            "WHERE ticker IS NOT NULL AND ticker != ''"
        )
        result = await self._d1.execute_sql(sql)
        rows = _extract_d1_rows(result)

        history: dict[str, set[str]] = {}
        for row in rows:
            ticker = row.get("ticker", "")
            agency = row.get("agency", "")
            if ticker and agency:
                history.setdefault(ticker, set()).add(agency)

        return history

    def _send_contract_alert(self, contract: dict[str, Any]) -> None:
        """Send an email alert for a significant contract award."""
        ticker = contract.get("ticker", "UNKNOWN")
        amount = contract.get("amount", 0)
        agency = contract.get("agency", "Unknown Agency")
        score = contract.get("total_score", 0)
        recipient = contract.get("recipient_name", "Unknown")

        amount_display = f"${amount:,.0f}"
        subject = f"Gov Contract Alert: {ticker} — {amount_display} from {agency}"
        message = (
            f"<h2>Government Contract Alert</h2>"
            f"<p><strong>Ticker:</strong> {ticker}</p>"
            f"<p><strong>Recipient:</strong> {recipient}</p>"
            f"<p><strong>Amount:</strong> {amount_display}</p>"
            f"<p><strong>Agency:</strong> {agency}</p>"
            f"<p><strong>Impact Score:</strong> {score:.2f}</p>"
            f"<p><strong>Award Date:</strong> {contract.get('award_date', 'N/A')}</p>"
            f"<p><strong>Description:</strong> {contract.get('description', 'N/A')}</p>"
        )
        self._email.send_system_alert(subject, message)

    # ── Scoring engine integration ──────────────────────────────────────

    async def get_contract_z_scores(
        self,
        tickers: list[str],
    ) -> dict[str, float]:
        """
        Compute cross-sectional contract z-scores for a list of tickers.

        For each ticker, combines:
        - Recent contract scores (average ``total_score`` in last 30 days)
        - Momentum velocity (from ``contract_momentum`` table)

        The raw composite is then z-scored across the provided universe.
        This method is called from the pipeline to feed into the
        ``ScoringEngine`` as ``contract_z``.

        Parameters
        ----------
        tickers:
            List of stock tickers to compute z-scores for.

        Returns
        -------
        dict[str, float]
            Mapping of ticker → contract_z score (cross-sectional z-score,
            clipped to [-3, 3]).
        """
        if not tickers:
            return {}

        # Fetch momentum data for all requested tickers.
        placeholders = ", ".join("?" for _ in tickers)
        sql = (
            "SELECT ticker, velocity, count_30d, value_30d "
            "FROM contract_momentum "
            f"WHERE ticker IN ({placeholders})"
        )
        result = await self._d1.execute_sql(sql, list(tickers))
        momentum_rows = _extract_d1_rows(result)

        momentum_by_ticker: dict[str, dict[str, float]] = {}
        for row in momentum_rows:
            t = row.get("ticker", "")
            if t:
                momentum_by_ticker[t] = {
                    "velocity": float(row.get("velocity", 0)),
                    "count_30d": float(row.get("count_30d", 0)),
                    "value_30d": float(row.get("value_30d", 0)),
                }

        # Fetch recent average contract scores (last 30 days).
        cutoff_30d = (
            dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=30)
        ).strftime("%Y-%m-%d")
        sql_scores = (
            "SELECT ticker, AVG(total_score) AS avg_score "
            "FROM gov_contracts "
            f"WHERE ticker IN ({placeholders}) AND award_date >= ? "
            "GROUP BY ticker"
        )
        score_params: list[Any] = list(tickers) + [cutoff_30d]
        score_result = await self._d1.execute_sql(sql_scores, score_params)
        score_rows = _extract_d1_rows(score_result)

        avg_scores: dict[str, float] = {}
        for row in score_rows:
            t = row.get("ticker", "")
            if t:
                avg_scores[t] = float(row.get("avg_score", 0))

        # Build raw composite for each ticker.
        # Raw = 0.5 * avg_contract_score + 0.5 * normalized_velocity
        raw_values: dict[str, float] = {}
        for ticker in tickers:
            avg_score = avg_scores.get(ticker, 0.0)
            momentum = momentum_by_ticker.get(ticker, {})
            velocity = momentum.get("velocity", 0.0)

            # Normalize velocity: scale by 100 to bring into comparable range
            # with the 0-1 contract score.
            velocity_scaled = velocity * 100.0

            raw = 0.5 * avg_score + 0.5 * velocity_scaled
            raw_values[ticker] = raw

        # Cross-sectional z-score normalization.
        if not raw_values:
            return {t: 0.0 for t in tickers}

        values = list(raw_values.values())
        mean = np.mean(values) if values else 0.0
        std = np.std(values) if values else 0.0

        z_scores: dict[str, float] = {}
        for ticker in tickers:
            raw = raw_values.get(ticker, 0.0)
            if std > 0:
                z = (raw - mean) / std
            else:
                z = 0.0
            # Clip to [-3, 3].
            z = max(-3.0, min(3.0, z))
            z_scores[ticker] = round(float(z), 4)

        logger.info(
            "contracts.z_scores_computed",
            tickers_requested=len(tickers),
            tickers_with_data=len([v for v in z_scores.values() if v != 0.0]),
        )

        return z_scores
