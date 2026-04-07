"""
Supabase client for persistent state that the dashboard reads in real time.

Tables managed here:
    - ``signals``               — actionable trade signals
    - ``analysis_snapshots``    — latest composite score per stock
    - ``bot_status``            — singleton row with heartbeat / loop state
    - ``error_groups``          — deduplicated error fingerprints
    - ``error_events``          — individual occurrences linked to a group
    - ``app_logs``              — structured application log events

We use the *service role* key so the backend can bypass Row-Level Security.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import structlog
from supabase import Client, create_client

from app.core.config import Settings

logger = structlog.get_logger(__name__)


class SupabaseClient:
    """Thin async-friendly wrapper around the Supabase Python client."""

    def __init__(self, settings: Settings) -> None:
        url = settings.SUPABASE_URL
        key = settings.SUPABASE_SERVICE_KEY.get_secret_value()
        self._client: Client = create_client(url, key)

    # ── Signals ──────────────────────────────────────────────────────────

    def insert_signals(self, signals: list[dict[str, Any]]) -> None:
        """Bulk-insert trade signals."""
        if not signals:
            return
        try:
            self._client.table("signals").insert(signals).execute()
            logger.info("supabase.insert_signals", count=len(signals))
        except Exception as exc:
            logger.error("supabase.insert_signals_failed", error=str(exc))

    def get_signals(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return recent signals ordered by creation time descending."""
        try:
            resp = (
                self._client.table("signals")
                .select("*")
                .order("created_at", desc=True)
                .range(offset, offset + limit - 1)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            logger.error("supabase.get_signals_failed", error=str(exc))
            return []

    def get_signal_by_id(self, signal_id: str) -> dict[str, Any] | None:
        """Fetch a single signal by its UUID."""
        try:
            resp = (
                self._client.table("signals")
                .select("*")
                .eq("id", signal_id)
                .single()
                .execute()
            )
            return resp.data
        except Exception as exc:
            logger.error("supabase.get_signal_by_id_failed", error=str(exc))
            return None

    # ── Analysis snapshots ───────────────────────────────────────────────

    def upsert_analysis_snapshots(self, snapshots: list[dict[str, Any]]) -> None:
        """
        UPSERT analysis snapshots (one row per ticker).

        The ``ticker`` column is the natural key used for conflict resolution.
        """
        if not snapshots:
            return
        try:
            self._client.table("analysis_snapshots").upsert(
                snapshots,
                on_conflict="ticker",
            ).execute()
            logger.info("supabase.upsert_snapshots", count=len(snapshots))
        except Exception as exc:
            logger.error("supabase.upsert_snapshots_failed", error=str(exc))

    def get_analysis_snapshots(
        self,
        limit: int = 500,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return all analysis snapshots, ordered by composite_score descending."""
        try:
            resp = (
                self._client.table("analysis_snapshots")
                .select("*")
                .order("composite_score", desc=True)
                .range(offset, offset + limit - 1)
                .execute()
            )
            return resp.data or []
        except Exception as exc:
            logger.error("supabase.get_analysis_snapshots_failed", error=str(exc))
            return []

    def get_analysis_snapshot(self, ticker: str) -> dict[str, Any] | None:
        """Fetch the snapshot for a specific ticker."""
        try:
            resp = (
                self._client.table("analysis_snapshots")
                .select("*")
                .eq("ticker", ticker)
                .single()
                .execute()
            )
            return resp.data
        except Exception as exc:
            logger.error("supabase.get_analysis_snapshot_failed", error=str(exc))
            return None

    # ── Bot status ───────────────────────────────────────────────────────

    def update_bot_status(self, **kwargs: Any) -> None:
        """
        Update the singleton ``bot_status`` row (id = 1).

        Common fields: ``is_running``, ``last_poll_at``, ``last_poll_duration_ms``,
        ``active_provider``, ``tickers_tracked``, ``signals_today``, ``errors_today``.
        """
        try:
            kwargs["updated_at"] = dt.datetime.now(tz=dt.timezone.utc).isoformat()
            self._client.table("bot_status").upsert(
                {"id": 1, **kwargs},
                on_conflict="id",
            ).execute()
        except Exception as exc:
            logger.error("supabase.update_bot_status_failed", error=str(exc))

    def get_bot_status(self) -> dict[str, Any]:
        """Return the singleton bot_status row, or sensible defaults."""
        try:
            resp = (
                self._client.table("bot_status")
                .select("*")
                .eq("id", 1)
                .single()
                .execute()
            )
            return resp.data or {}
        except Exception:
            return {}

    # ── Error tracking ───────────────────────────────────────────────────

    def insert_error_group(
        self,
        fingerprint: str,
        error_type: str,
        message: str,
        severity: str = "error",
    ) -> int | None:
        """
        Insert or update a deduplicated error group.

        Returns the group ID on success, or ``None`` on failure.
        """
        try:
            # Try to find existing group by fingerprint.
            existing = (
                self._client.table("error_groups")
                .select("id, occurrence_count")
                .eq("fingerprint", fingerprint)
                .maybe_single()
                .execute()
            )

            if existing.data:
                group_id = existing.data["id"]
                new_count = existing.data.get("occurrence_count", 0) + 1
                self._client.table("error_groups").update(
                    {
                        "occurrence_count": new_count,
                        "last_seen_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                    }
                ).eq("id", group_id).execute()
                return group_id  # type: ignore[no-any-return]
            else:
                resp = (
                    self._client.table("error_groups")
                    .insert(
                        {
                            "fingerprint": fingerprint,
                            "error_type": error_type,
                            "message": message[:500],
                            "severity": severity,
                            "status": "unresolved",
                            "occurrence_count": 1,
                            "first_seen_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                            "last_seen_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                        }
                    )
                    .execute()
                )
                return resp.data[0]["id"] if resp.data else None
        except Exception as exc:
            logger.error("supabase.insert_error_group_failed", error=str(exc))
            return None

    def insert_error_event(
        self,
        group_id: int,
        traceback: str,
        context: dict[str, Any] | None = None,
        request_id: str = "",
    ) -> None:
        """Insert an individual error occurrence linked to a group."""
        try:
            self._client.table("error_events").insert(
                {
                    "group_id": group_id,
                    "traceback": traceback[:5000],
                    "context": context or {},
                    "request_id": request_id,
                    "created_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                }
            ).execute()
        except Exception as exc:
            logger.error("supabase.insert_error_event_failed", error=str(exc))

    def get_error_groups(
        self,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """List error groups, optionally filtered by status."""
        try:
            query = (
                self._client.table("error_groups")
                .select("*")
                .order("last_seen_at", desc=True)
                .limit(limit)
            )
            if status:
                query = query.eq("status", status)
            resp = query.execute()
            return resp.data or []
        except Exception as exc:
            logger.error("supabase.get_error_groups_failed", error=str(exc))
            return []

    def get_error_group_with_events(
        self,
        group_id: int,
    ) -> dict[str, Any] | None:
        """Fetch a single error group together with its most recent events."""
        try:
            group_resp = (
                self._client.table("error_groups")
                .select("*")
                .eq("id", group_id)
                .single()
                .execute()
            )
            if not group_resp.data:
                return None

            events_resp = (
                self._client.table("error_events")
                .select("*")
                .eq("group_id", group_id)
                .order("created_at", desc=True)
                .limit(20)
                .execute()
            )
            group = group_resp.data
            group["events"] = events_resp.data or []
            return group
        except Exception as exc:
            logger.error("supabase.get_error_group_with_events_failed", error=str(exc))
            return None

    def update_error_group_status(
        self,
        group_id: int,
        status: str,
    ) -> bool:
        """Update the status of an error group (e.g. resolve, ignore)."""
        try:
            self._client.table("error_groups").update(
                {"status": status}
            ).eq("id", group_id).execute()
            return True
        except Exception as exc:
            logger.error("supabase.update_error_group_status_failed", error=str(exc))
            return False

    # ── Application logs ─────────────────────────────────────────────────

    def insert_app_log(
        self,
        level: str,
        event_type: str,
        message: str,
        context: dict[str, Any] | None = None,
    ) -> None:
        """Write a structured log event to the ``app_logs`` table."""
        try:
            self._client.table("app_logs").insert(
                {
                    "level": level,
                    "event_type": event_type,
                    "message": message[:2000],
                    "context": context or {},
                    "created_at": dt.datetime.now(tz=dt.timezone.utc).isoformat(),
                }
            ).execute()
        except Exception as exc:
            # Intentionally silent — we do not want log-writing failures to
            # cascade into more errors.
            logger.debug("supabase.insert_app_log_failed", error=str(exc))

    # ── Maintenance ──────────────────────────────────────────────────────

    def cleanup_old_data(self) -> None:
        """Run retention policies — delete data older than the configured windows."""
        cutoff_signals = (
            dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=90)
        ).isoformat()
        cutoff_events = (
            dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=30)
        ).isoformat()
        cutoff_logs = (
            dt.datetime.now(tz=dt.timezone.utc) - dt.timedelta(days=7)
        ).isoformat()

        try:
            self._client.table("signals").delete().lt(
                "created_at", cutoff_signals
            ).execute()
            self._client.table("error_events").delete().lt(
                "created_at", cutoff_events
            ).execute()
            self._client.table("app_logs").delete().lt(
                "created_at", cutoff_logs
            ).execute()
            logger.info("supabase.cleanup_old_data_done")
        except Exception as exc:
            logger.error("supabase.cleanup_old_data_failed", error=str(exc))

    # ── Health ───────────────────────────────────────────────────────────

    def health_check(self) -> bool:
        """Return *True* when Supabase is reachable."""
        try:
            resp = (
                self._client.table("bot_status")
                .select("id")
                .limit(1)
                .execute()
            )
            return True
        except Exception:
            return False
