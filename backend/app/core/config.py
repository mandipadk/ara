"""
Application configuration via Pydantic Settings.

All configuration is loaded from environment variables (or a .env file in
development).  Secrets are never logged or serialised to JSON responses.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration — every env var the backend needs lives here."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── General ──────────────────────────────────────────────────────────
    ENVIRONMENT: Literal["development", "production"] = "development"
    RENDER_EXTERNAL_URL: str = ""
    API_SECRET_KEY: SecretStr = SecretStr("change-me-in-production")

    # ── Alpaca (primary market data) ─────────────────────────────────────
    ALPACA_API_KEY: SecretStr = SecretStr("")
    ALPACA_SECRET_KEY: SecretStr = SecretStr("")
    ALPACA_BASE_URL: str = "https://paper-api.alpaca.markets"

    # ── Cloudflare D1 (time-series storage) ──────────────────────────────
    CF_ACCOUNT_ID: str = ""
    CF_D1_DATABASE_ID: str = ""
    CF_API_TOKEN: SecretStr = SecretStr("")

    # ── Cloudflare R2 (S3-compatible object storage) ─────────────────────
    CF_R2_ENDPOINT: str = ""
    CF_R2_ACCESS_KEY_ID: SecretStr = SecretStr("")
    CF_R2_SECRET_ACCESS_KEY: SecretStr = SecretStr("")
    CF_R2_BUCKET: str = "ara-models"

    # ── Supabase ─────────────────────────────────────────────────────────
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: SecretStr = SecretStr("")

    # ── Resend (email) ───────────────────────────────────────────────────
    RESEND_API_KEY: SecretStr = SecretStr("")
    ALERT_EMAIL_TO: str = ""
    ALERT_EMAIL_FROM: str = "Ara Bot <ara@notifications.example.com>"

    # ── Frontend (CORS + links in emails) ──────────────────────────────
    FRONTEND_URL: str = "http://localhost:3000"
    DASHBOARD_URL: str = ""  # If empty, falls back to FRONTEND_URL

    # ── Polling ──────────────────────────────────────────────────────────
    POLL_INTERVAL_SECONDS: int = Field(default=300, ge=60)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached singleton of the application settings."""
    return Settings()
