"""
Notification engine — production-quality email service via **Resend**.

Responsibilities
~~~~~~~~~~~~~~~~
* **Signal alerts** — rich HTML emails for trade signals with factor breakdowns
* **System alerts** — severity-graded ops notifications with fingerprint dedup
* **Contract alerts** — government contract notifications (Phase 4)
* **Daily digest** — end-of-day summary of all signals and pipeline health

Rate-limiting
~~~~~~~~~~~~~
* Per-ticker cooldown: 4 h for same direction, instant on direction flip
* Daily cap: 20 signal emails
* System alerts: max 1 per fingerprint per hour
* Contract alerts: max 1 per ``contract_id``
* Daily digest: exactly once per calendar day

All state is in-memory (resets on deploy) which is acceptable for a
single-instance Render deployment.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import time
from typing import Any

import resend
import structlog

from app.core.config import Settings

logger = structlog.get_logger(__name__)

# ── Rate-limit constants ──────────────────────────────────────────────────────

_TICKER_COOLDOWN_SECONDS = 4 * 60 * 60          # 4 hours same direction
_MAX_SIGNAL_EMAILS_PER_DAY = 20
_SYSTEM_ALERT_COOLDOWN_SECONDS = 60 * 60         # 1 hour per fingerprint
_DAILY_DIGEST_LIMIT = 1                          # once per day

# ── Design tokens ─────────────────────────────────────────────────────────────

_BG = "#0a0a0a"
_CARD = "#1a1a1a"
_CARD_BORDER = "#2a2a2a"
_TEXT = "#e5e5e5"
_TEXT_MUTED = "#a3a3a3"
_TEXT_DIM = "#737373"
_GREEN = "#22c55e"
_GREEN_BG = "#052e16"
_RED = "#ef4444"
_RED_BG = "#450a0a"
_YELLOW = "#eab308"
_YELLOW_BG = "#422006"
_BLUE = "#3b82f6"
_BLUE_BG = "#172554"
_ACCENT = "#8b5cf6"


class EmailService:
    """
    Production notification engine backed by the Resend API.

    Construct with a ``Settings`` instance.  All ``send_*`` methods return
    ``True`` when the email was dispatched (or would be in dry-run),
    ``False`` when suppressed by rate limits or disabled.
    """

    def __init__(self, settings: Settings) -> None:
        resend.api_key = settings.RESEND_API_KEY.get_secret_value()
        self._from_address: str = settings.ALERT_EMAIL_FROM
        self._to_address: str = settings.ALERT_EMAIL_TO
        self._dashboard_url: str = getattr(settings, "DASHBOARD_URL", None) or settings.FRONTEND_URL
        self._enabled: bool = bool(
            settings.RESEND_API_KEY.get_secret_value() and settings.ALERT_EMAIL_TO
        )

        # ── Rate-limit state ────────────────────────────────────────────
        # ticker → (direction, monotonic_time)
        self._last_email_by_ticker: dict[str, tuple[str, float]] = {}
        self._signal_emails_today: int = 0
        self._day_marker: str = ""

        # fingerprint → last_sent monotonic time
        self._system_alert_cooldowns: dict[str, float] = {}

        # contract IDs already alerted
        self._contract_alert_sent: set[str] = set()

        self._digest_sent_today: bool = False

    # ╔═══════════════════════════════════════════════════════════════════╗
    # ║                         PUBLIC  API                              ║
    # ╚═══════════════════════════════════════════════════════════════════╝

    def send_signal_alert(self, signal: dict[str, Any]) -> bool:
        """
        Send a rich trade-signal notification email.

        Rate limits:
        * 4-hour cooldown per ticker for the same direction
        * Instant delivery on direction flip
        * 20 signal emails per calendar day
        """
        if not self._enabled:
            logger.debug("email.signal_alert_skipped", reason="disabled")
            return False

        ticker = signal.get("ticker", "UNKNOWN")
        direction = signal.get("signal", signal.get("direction", "N/A")).lower()
        confidence = signal.get("confidence", 0)
        confidence_pct = round(confidence * 100) if confidence <= 1 else round(confidence)

        # ── Daily cap ───────────────────────────────────────────────────
        self._maybe_reset_daily_counters()
        if self._signal_emails_today >= _MAX_SIGNAL_EMAILS_PER_DAY:
            logger.info("email.signal_alert_skipped", reason="daily_cap", ticker=ticker)
            return False

        # ── Per-ticker cooldown (with direction-flip bypass) ────────────
        now = time.monotonic()
        prev = self._last_email_by_ticker.get(ticker)
        if prev is not None:
            prev_direction, prev_ts = prev
            elapsed = now - prev_ts
            same_direction = prev_direction == direction
            if same_direction and elapsed < _TICKER_COOLDOWN_SECONDS:
                remaining = _TICKER_COOLDOWN_SECONDS - elapsed
                logger.info(
                    "email.signal_alert_skipped",
                    reason="ticker_cooldown",
                    ticker=ticker,
                    remaining_seconds=round(remaining),
                )
                return False
            # direction flip → fall through immediately

        # ── Compose and send ────────────────────────────────────────────
        direction_label = direction.upper()
        subject = f"[ARA] {direction_label} Signal: {ticker} \u2014 Confidence {confidence_pct}%"
        body = self._render_signal_html(signal)

        success = self._send(subject, body)
        if success:
            self._last_email_by_ticker[ticker] = (direction, now)
            self._signal_emails_today += 1
        return success

    def send_system_alert(
        self,
        title: str,
        severity: str = "warning",
        message: str = "",
        details: dict[str, Any] | None = None,
    ) -> bool:
        """
        Send a system-level alert with severity grading.

        Parameters
        ----------
        title:
            Short headline (also used in the subject line).
        severity:
            One of ``"info"``, ``"warning"``, ``"error"``, ``"critical"``.
        message:
            Human-readable body text.  If omitted, *title* is used.
        details:
            Optional dict of structured context rendered as a key/value table.

        Rate limit: max 1 email per fingerprint (title hash) per hour.

        .. note::

            For backward compatibility, calling with two positional strings
            ``send_system_alert("Title", "Message body")`` still works —
            ``severity`` defaults to ``"warning"`` and the second arg is
            treated as *message* if it is not a recognized severity level.
        """
        if not self._enabled:
            return False

        # Backward compatibility: old callers pass (subject, message).
        _SEVERITY_LEVELS = ("info", "warning", "error", "critical")
        if severity not in _SEVERITY_LEVELS:
            # The second arg is actually the message, not a severity.
            message = severity
            severity = "warning"

        if not message:
            message = title

        if details is None:
            details = {}

        # ── Fingerprint-based cooldown ──────────────────────────────────
        fingerprint = hashlib.md5(title.encode()).hexdigest()[:12]
        now = time.monotonic()
        last_sent = self._system_alert_cooldowns.get(fingerprint, 0.0)
        if now - last_sent < _SYSTEM_ALERT_COOLDOWN_SECONDS:
            logger.info(
                "email.system_alert_skipped",
                reason="fingerprint_cooldown",
                title=title,
            )
            return False

        subject = f"[ARA] {severity.upper()}: {title}"
        body = self._render_system_html(title, severity, message, details)

        success = self._send(subject, body)
        if success:
            self._system_alert_cooldowns[fingerprint] = now
        return success

    def send_contract_alert(self, contract: dict[str, Any]) -> bool:
        """
        Send a government contract notification (Phase 4).

        Rate limit: max 1 email per ``contract_id`` (lifetime of process).
        """
        if not self._enabled:
            return False

        contract_id = str(contract.get("contract_id", contract.get("id", "")))
        if not contract_id:
            logger.warning("email.contract_alert_skipped", reason="no_contract_id")
            return False

        if contract_id in self._contract_alert_sent:
            logger.info(
                "email.contract_alert_skipped",
                reason="already_sent",
                contract_id=contract_id,
            )
            return False

        ticker = contract.get("ticker", "N/A")
        title = contract.get("title", "Government Contract Award")
        subject = f"[ARA] Contract Alert: {ticker} \u2014 {title[:60]}"
        body = self._render_contract_html(contract)

        success = self._send(subject, body)
        if success:
            self._contract_alert_sent.add(contract_id)
        return success

    def send_daily_digest(
        self,
        signals: list[dict[str, Any]],
        stats: dict[str, Any],
    ) -> bool:
        """
        Send the end-of-day trading digest.

        Parameters
        ----------
        signals:
            All signals generated today.
        stats:
            Pipeline health stats (uptime, errors, data_source, regime, etc.)

        Rate limit: exactly once per calendar day.
        """
        if not self._enabled:
            return False

        self._maybe_reset_daily_counters()
        if self._digest_sent_today:
            logger.info("email.daily_digest_skipped", reason="already_sent_today")
            return False

        buy_signals = [s for s in signals if s.get("signal", s.get("direction", "")).lower() == "buy"]
        sell_signals = [s for s in signals if s.get("signal", s.get("direction", "")).lower() == "sell"]

        subject = (
            f"[ARA] Daily Trading Digest \u2014 "
            f"{len(signals)} Signals, {len(buy_signals)} Buy, {len(sell_signals)} Sell"
        )
        body = self._render_digest_html(signals, stats)

        success = self._send(subject, body)
        if success:
            self._digest_sent_today = True
        return success

    # ╔═══════════════════════════════════════════════════════════════════╗
    # ║                     HTML  TEMPLATE  HELPERS                      ║
    # ╚═══════════════════════════════════════════════════════════════════╝

    # ── Base template wrapper ───────────────────────────────────────────

    def _base_template(self, title: str, content: str) -> str:
        """Shared HTML wrapper — dark theme, responsive container, footer."""
        now_str = dt.datetime.now(tz=dt.timezone.utc).strftime("%B %d, %Y at %H:%M UTC")
        return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(title)}</title>
</head>
<body style="margin:0;padding:0;background-color:{_BG};font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;-webkit-font-smoothing:antialiased;">

<!-- Outer wrapper -->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color:{_BG};">
<tr><td align="center" style="padding:32px 16px;">

<!-- Container -->
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;width:100%;">

  <!-- Header -->
  <tr><td style="padding:0 0 24px 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
    <tr>
      <td style="font-size:20px;font-weight:700;color:{_TEXT};letter-spacing:0.5px;">
        <span style="color:{_ACCENT};">\u25C8</span>&nbsp;ARA
      </td>
      <td align="right" style="font-size:12px;color:{_TEXT_DIM};">
        {now_str}
      </td>
    </tr>
    </table>
  </td></tr>

  <!-- Content -->
  <tr><td>
    {content}
  </td></tr>

  <!-- Footer -->
  <tr><td style="padding:32px 0 0 0;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-top:1px solid {_CARD_BORDER};">
    <tr><td style="padding:20px 0 0 0;">
      <p style="margin:0 0 8px 0;font-size:12px;color:{_TEXT_DIM};line-height:1.5;">
        This is an automated notification from <strong style="color:{_TEXT_MUTED};">Ara Trading Intelligence</strong>.
        You are receiving this because your email is configured as the alert recipient.
      </p>
      <p style="margin:0;font-size:12px;color:{_TEXT_DIM};line-height:1.5;">
        <a href="{_esc(self._dashboard_url)}" style="color:{_ACCENT};text-decoration:none;">Open Dashboard</a>
        &nbsp;&middot;&nbsp;
        Generated {now_str}
      </p>
    </td></tr>
    </table>
  </td></tr>

</table>
<!-- /Container -->

</td></tr>
</table>
<!-- /Outer wrapper -->

</body>
</html>"""

    # ── Signal alert ────────────────────────────────────────────────────

    def _render_signal_html(self, signal: dict[str, Any]) -> str:
        """Render a rich trade-signal email with factor breakdown."""
        ticker = _esc(str(signal.get("ticker", "UNKNOWN")))
        direction = signal.get("signal", signal.get("direction", "N/A")).lower()
        score = signal.get("composite_score", 0)
        confidence = signal.get("confidence", 0)
        confidence_pct = round(confidence * 100) if confidence <= 1 else round(confidence)
        price = signal.get("price", 0)
        sector = _esc(str(signal.get("sector", "N/A")))
        regime = _esc(str(signal.get("regime", "N/A")))

        is_buy = direction == "buy"
        dir_color = _GREEN if is_buy else _RED
        dir_bg = _GREEN_BG if is_buy else _RED_BG
        dir_label = "BUY" if is_buy else "SELL"

        score_color = _GREEN if score > 0 else _RED if score < 0 else _TEXT_MUTED
        confidence_color = _GREEN if confidence_pct >= 70 else _YELLOW if confidence_pct >= 50 else _RED

        # Factor breakdown
        factors = signal.get("factors", {})
        top_factor = factors.get("top_factor", "")
        factor_rows = self._build_factor_rows(factors, top_factor)

        content = f"""\
    <!-- Signal Direction Badge -->
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;">
    <tr><td style="padding:32px;">

      <!-- Badge -->
      <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 auto 24px auto;">
      <tr><td align="center"
              style="background-color:{dir_bg};border:2px solid {dir_color};border-radius:8px;padding:12px 32px;">
        <span style="font-size:28px;font-weight:800;color:{dir_color};letter-spacing:2px;">{dir_label}</span>
      </td></tr>
      </table>

      <!-- Ticker + Price -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:24px;">
      <tr>
        <td align="center">
          <p style="margin:0 0 4px 0;font-size:36px;font-weight:800;color:{_TEXT};letter-spacing:1px;">{ticker}</p>
          <p style="margin:0;font-size:16px;color:{_TEXT_MUTED};">${price:,.2f} &middot; {sector}</p>
        </td>
      </tr>
      </table>

      <!-- Score + Confidence row -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
             style="margin-bottom:24px;background-color:{_BG};border-radius:8px;">
      <tr>
        <td width="50%" align="center" style="padding:16px;">
          <p style="margin:0 0 4px 0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:1px;">Composite Score</p>
          <p style="margin:0;font-size:28px;font-weight:700;color:{score_color};">{score:+.2f}</p>
        </td>
        <td width="50%" align="center" style="padding:16px;border-left:1px solid {_CARD_BORDER};">
          <p style="margin:0 0 4px 0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:1px;">Confidence</p>
          <p style="margin:0;font-size:28px;font-weight:700;color:{confidence_color};">{confidence_pct}%</p>
        </td>
      </tr>
      </table>

      <!-- Regime -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:24px;">
      <tr><td align="center">
        <span style="display:inline-block;background-color:{_BLUE_BG};color:{_BLUE};font-size:12px;font-weight:600;padding:4px 12px;border-radius:9999px;text-transform:uppercase;letter-spacing:0.5px;">
          {regime} regime
        </span>
      </td></tr>
      </table>

      <!-- Factor Breakdown -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
             style="background-color:{_BG};border-radius:8px;overflow:hidden;">
      <tr><td style="padding:16px 16px 8px 16px;">
        <p style="margin:0;font-size:13px;font-weight:600;color:{_TEXT_MUTED};text-transform:uppercase;letter-spacing:1px;">Factor Breakdown</p>
      </td></tr>
{factor_rows}
      </table>

      <!-- CTA Button -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:24px;">
      <tr><td align="center">
        <a href="{_esc(self._dashboard_url)}/signals"
           style="display:inline-block;background-color:{_ACCENT};color:#ffffff;font-size:14px;font-weight:600;text-decoration:none;padding:12px 32px;border-radius:8px;letter-spacing:0.3px;">
          View in Dashboard &rarr;
        </a>
      </td></tr>
      </table>

    </td></tr>
    </table>"""

        return self._base_template(f"{dir_label} Signal: {ticker}", content)

    # ── System alert ────────────────────────────────────────────────────

    def _render_system_html(
        self,
        title: str,
        severity: str,
        message: str,
        details: dict[str, Any],
    ) -> str:
        """Render a system alert email with severity badge and optional details table."""
        severity_colors: dict[str, tuple[str, str]] = {
            "info": (_BLUE, _BLUE_BG),
            "warning": (_YELLOW, _YELLOW_BG),
            "error": (_RED, _RED_BG),
            "critical": (_RED, _RED_BG),
        }
        sev_fg, sev_bg = severity_colors.get(severity, (_YELLOW, _YELLOW_BG))
        sev_label = severity.upper()

        # Details table rows
        detail_rows = ""
        if details:
            rows_html = ""
            for key, value in details.items():
                rows_html += f"""\
      <tr>
        <td style="padding:10px 16px;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};white-space:nowrap;">{_esc(str(key))}</td>
        <td style="padding:10px 16px;font-size:13px;color:{_TEXT};border-bottom:1px solid {_CARD_BORDER};word-break:break-all;">{_esc(str(value))}</td>
      </tr>
"""
            detail_rows = f"""\
      <!-- Details -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
             style="margin-top:20px;background-color:{_BG};border-radius:8px;overflow:hidden;">
      <tr><td style="padding:12px 16px 4px 16px;">
        <p style="margin:0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:1px;">Details</p>
      </td></tr>
      <tr><td style="padding:0 0 8px 0;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
{rows_html}
        </table>
      </td></tr>
      </table>"""

        content = f"""\
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;">
    <tr><td style="padding:32px;">

      <!-- Severity Badge -->
      <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:20px;">
      <tr><td style="background-color:{sev_bg};border:1px solid {sev_fg};border-radius:6px;padding:6px 16px;">
        <span style="font-size:12px;font-weight:700;color:{sev_fg};letter-spacing:1px;">{sev_label}</span>
      </td></tr>
      </table>

      <!-- Title -->
      <p style="margin:0 0 12px 0;font-size:22px;font-weight:700;color:{_TEXT};line-height:1.3;">
        {_esc(title)}
      </p>

      <!-- Message -->
      <p style="margin:0;font-size:15px;color:{_TEXT_MUTED};line-height:1.6;">
        {_esc(message)}
      </p>

{detail_rows}

    </td></tr>
    </table>"""

        return self._base_template(f"System Alert: {title}", content)

    # ── Contract alert ──────────────────────────────────────────────────

    def _render_contract_html(self, contract: dict[str, Any]) -> str:
        """Render a government contract notification email."""
        ticker = _esc(str(contract.get("ticker", "N/A")))
        title = _esc(str(contract.get("title", "Government Contract")))
        agency = _esc(str(contract.get("agency", "N/A")))
        amount = contract.get("amount", contract.get("value", 0))
        contract_id = _esc(str(contract.get("contract_id", contract.get("id", "N/A"))))
        award_date = _esc(str(contract.get("award_date", "N/A")))
        description = _esc(str(contract.get("description", "")))

        # Format amount
        try:
            amount_num = float(amount)
            if amount_num >= 1_000_000_000:
                amount_str = f"${amount_num / 1_000_000_000:,.1f}B"
            elif amount_num >= 1_000_000:
                amount_str = f"${amount_num / 1_000_000:,.1f}M"
            elif amount_num >= 1_000:
                amount_str = f"${amount_num / 1_000:,.1f}K"
            else:
                amount_str = f"${amount_num:,.2f}"
        except (ValueError, TypeError):
            amount_str = "N/A"

        content = f"""\
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;">
    <tr><td style="padding:32px;">

      <!-- Type badge -->
      <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:20px;">
      <tr><td style="background-color:{_BLUE_BG};border:1px solid {_BLUE};border-radius:6px;padding:6px 16px;">
        <span style="font-size:12px;font-weight:700;color:{_BLUE};letter-spacing:1px;">CONTRACT AWARD</span>
      </td></tr>
      </table>

      <!-- Ticker + Amount -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:20px;">
      <tr>
        <td>
          <p style="margin:0 0 4px 0;font-size:28px;font-weight:800;color:{_TEXT};">{ticker}</p>
          <p style="margin:0;font-size:14px;color:{_TEXT_MUTED};">{title}</p>
        </td>
        <td align="right" valign="top">
          <p style="margin:0;font-size:24px;font-weight:700;color:{_GREEN};">{amount_str}</p>
        </td>
      </tr>
      </table>

      <!-- Details -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
             style="background-color:{_BG};border-radius:8px;overflow:hidden;">
      <tr>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};">Agency</td>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT};border-bottom:1px solid {_CARD_BORDER};">{agency}</td>
      </tr>
      <tr>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};">Contract ID</td>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT};border-bottom:1px solid {_CARD_BORDER};font-family:monospace;font-size:12px;">{contract_id}</td>
      </tr>
      <tr>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT_DIM};">Award Date</td>
        <td style="padding:12px 16px;font-size:13px;color:{_TEXT};">{award_date}</td>
      </tr>
      </table>

      <!-- Description -->
      {"" if not description else f'''
      <p style="margin:20px 0 0 0;font-size:14px;color:{_TEXT_MUTED};line-height:1.6;">{description}</p>
      '''}

      <!-- CTA -->
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:24px;">
      <tr><td align="center">
        <a href="{_esc(self._dashboard_url)}/contracts"
           style="display:inline-block;background-color:{_ACCENT};color:#ffffff;font-size:14px;font-weight:600;text-decoration:none;padding:12px 32px;border-radius:8px;">
          View Contract Details &rarr;
        </a>
      </td></tr>
      </table>

    </td></tr>
    </table>"""

        return self._base_template(f"Contract Alert: {ticker}", content)

    # ── Daily digest ────────────────────────────────────────────────────

    def _render_digest_html(
        self,
        signals: list[dict[str, Any]],
        stats: dict[str, Any],
    ) -> str:
        """Render the end-of-day summary email."""
        buy_signals = [s for s in signals if s.get("signal", s.get("direction", "")).lower() == "buy"]
        sell_signals = [s for s in signals if s.get("signal", s.get("direction", "")).lower() == "sell"]

        avg_confidence = 0.0
        if signals:
            confs = [s.get("confidence", 0) for s in signals]
            avg_confidence = sum(confs) / len(confs)
        avg_conf_pct = round(avg_confidence * 100) if avg_confidence <= 1 else round(avg_confidence)

        uptime = _esc(str(stats.get("uptime", "N/A")))
        errors = stats.get("errors_today", stats.get("errors", 0))
        data_source = _esc(str(stats.get("data_source", stats.get("provider", "N/A"))))
        regime = _esc(str(stats.get("regime", "N/A")))

        today_str = dt.datetime.now(tz=dt.timezone.utc).strftime("%A, %B %d, %Y")

        # ── Top 5 buy signals table
        top_buy_html = self._build_signal_table(
            sorted(buy_signals, key=lambda s: abs(s.get("composite_score", 0)), reverse=True)[:5],
            "Top Buy Signals",
            _GREEN,
            _GREEN_BG,
        )

        # ── Top 5 sell signals table
        top_sell_html = self._build_signal_table(
            sorted(sell_signals, key=lambda s: abs(s.get("composite_score", 0)), reverse=True)[:5],
            "Top Sell Signals",
            _RED,
            _RED_BG,
        )

        content = f"""\
    <!-- Date header -->
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:24px;">
    <tr><td align="center">
      <p style="margin:0 0 4px 0;font-size:12px;font-weight:600;color:{_ACCENT};text-transform:uppercase;letter-spacing:2px;">Daily Digest</p>
      <p style="margin:0;font-size:18px;font-weight:600;color:{_TEXT};">{today_str}</p>
    </td></tr>
    </table>

    <!-- Summary stats -->
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;margin-bottom:20px;">
    <tr>
      <td width="25%" align="center" style="padding:20px 8px;">
        <p style="margin:0 0 4px 0;font-size:24px;font-weight:700;color:{_TEXT};">{len(signals)}</p>
        <p style="margin:0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;">Signals</p>
      </td>
      <td width="25%" align="center" style="padding:20px 8px;border-left:1px solid {_CARD_BORDER};">
        <p style="margin:0 0 4px 0;font-size:24px;font-weight:700;color:{_GREEN};">{len(buy_signals)}</p>
        <p style="margin:0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;">Buy</p>
      </td>
      <td width="25%" align="center" style="padding:20px 8px;border-left:1px solid {_CARD_BORDER};">
        <p style="margin:0 0 4px 0;font-size:24px;font-weight:700;color:{_RED};">{len(sell_signals)}</p>
        <p style="margin:0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;">Sell</p>
      </td>
      <td width="25%" align="center" style="padding:20px 8px;border-left:1px solid {_CARD_BORDER};">
        <p style="margin:0 0 4px 0;font-size:24px;font-weight:700;color:{_BLUE};">{avg_conf_pct}%</p>
        <p style="margin:0;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;">Avg Conf</p>
      </td>
    </tr>
    </table>

{top_buy_html}

{top_sell_html}

    <!-- Pipeline Health -->
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;margin-top:20px;">
    <tr><td style="padding:16px 20px 8px 20px;">
      <p style="margin:0;font-size:13px;font-weight:600;color:{_TEXT_MUTED};text-transform:uppercase;letter-spacing:1px;">Pipeline Health</p>
    </td></tr>
    <tr><td style="padding:0 20px 16px 20px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
      <tr>
        <td style="padding:10px 0;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};">Uptime</td>
        <td align="right" style="padding:10px 0;font-size:13px;color:{_TEXT};border-bottom:1px solid {_CARD_BORDER};">{uptime}</td>
      </tr>
      <tr>
        <td style="padding:10px 0;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};">Errors Today</td>
        <td align="right" style="padding:10px 0;font-size:13px;color:{_RED if errors else _GREEN};border-bottom:1px solid {_CARD_BORDER};">{errors}</td>
      </tr>
      <tr>
        <td style="padding:10px 0;font-size:13px;color:{_TEXT_DIM};border-bottom:1px solid {_CARD_BORDER};">Data Source</td>
        <td align="right" style="padding:10px 0;font-size:13px;color:{_TEXT};border-bottom:1px solid {_CARD_BORDER};">{data_source}</td>
      </tr>
      <tr>
        <td style="padding:10px 0;font-size:13px;color:{_TEXT_DIM};">Market Regime</td>
        <td align="right" style="padding:10px 0;font-size:13px;color:{_BLUE};font-weight:600;">{regime}</td>
      </tr>
      </table>
    </td></tr>
    </table>

    <!-- CTA -->
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-top:24px;">
    <tr><td align="center">
      <a href="{_esc(self._dashboard_url)}"
         style="display:inline-block;background-color:{_ACCENT};color:#ffffff;font-size:14px;font-weight:600;text-decoration:none;padding:12px 32px;border-radius:8px;">
        Open Dashboard &rarr;
      </a>
    </td></tr>
    </table>"""

        return self._base_template("Daily Trading Digest", content)

    # ╔═══════════════════════════════════════════════════════════════════╗
    # ║                         INTERNALS                                ║
    # ╚═══════════════════════════════════════════════════════════════════╝

    def _send(self, subject: str, html_body: str) -> bool:
        """Low-level dispatch via the Resend SDK."""
        try:
            resend.Emails.send(
                {
                    "from": self._from_address,
                    "to": [self._to_address],
                    "subject": subject,
                    "html": html_body,
                }
            )
            logger.info("email.sent", subject=subject)
            return True
        except Exception as exc:
            logger.error("email.send_failed", error=str(exc), subject=subject)
            return False

    def _maybe_reset_daily_counters(self) -> None:
        """Reset all per-day counters when the calendar date rolls over."""
        today = dt.date.today().isoformat()
        if today != self._day_marker:
            self._signal_emails_today = 0
            self._digest_sent_today = False
            self._day_marker = today

    # ── Factor table builder ────────────────────────────────────────────

    def _build_factor_rows(self, factors: dict[str, Any], top_factor: str) -> str:
        """Build HTML table rows for the signal factor breakdown."""
        factor_names = ["trend", "momentum", "volume", "volatility", "contract", "ml"]
        factor_icons = {
            "trend": "\u2197",       # ↗
            "momentum": "\u26A1",    # ⚡
            "volume": "\u25AE",      # ▮
            "volatility": "\u223F",  # ∿
            "contract": "\U0001F4DC",  # 📜
            "ml": "\U0001F916",      # 🤖
        }
        rows = ""
        for name in factor_names:
            factor_data = factors.get(name)
            if factor_data is None:
                continue

            value = factor_data.get("value", 0) if isinstance(factor_data, dict) else 0
            label = factor_data.get("label", "") if isinstance(factor_data, dict) else str(factor_data)

            val_color = _GREEN if value > 0.5 else _RED if value < -0.5 else _TEXT_MUTED
            is_top = name == top_factor
            icon = factor_icons.get(name, "\u2022")
            display_name = name.capitalize()

            # Visual bar: a proportional colored bar (max 100px wide for |z| >= 2)
            bar_width = min(int(abs(value) / 2.0 * 100), 100)
            bar_color = _GREEN if value > 0 else _RED if value < 0 else _TEXT_DIM

            top_marker = ""
            if is_top:
                top_marker = f'<span style="display:inline-block;background-color:{_ACCENT};color:#fff;font-size:9px;font-weight:700;padding:1px 6px;border-radius:3px;margin-left:8px;vertical-align:middle;">TOP</span>'

            rows += f"""\
      <tr>
        <td style="padding:10px 16px;border-bottom:1px solid {_CARD_BORDER};white-space:nowrap;">
          <span style="font-size:14px;">{icon}</span>
          <span style="font-size:13px;font-weight:600;color:{_TEXT};margin-left:6px;">{display_name}</span>
          {top_marker}
        </td>
        <td style="padding:10px 8px;border-bottom:1px solid {_CARD_BORDER};width:110px;">
          <table role="presentation" cellpadding="0" cellspacing="0" border="0" style="width:100px;height:6px;background-color:{_CARD_BORDER};border-radius:3px;">
          <tr><td style="width:{bar_width}px;height:6px;background-color:{bar_color};border-radius:3px;"></td>
              <td style="height:6px;"></td></tr>
          </table>
        </td>
        <td align="right" style="padding:10px 16px;border-bottom:1px solid {_CARD_BORDER};white-space:nowrap;">
          <span style="font-size:14px;font-weight:700;color:{val_color};font-variant-numeric:tabular-nums;">{value:+.2f}</span>
        </td>
      </tr>
      <tr>
        <td colspan="3" style="padding:0 16px 6px 40px;border-bottom:1px solid {_CARD_BORDER};">
          <span style="font-size:12px;color:{_TEXT_DIM};">{_esc(label)}</span>
        </td>
      </tr>
"""
        return rows

    # ── Signal summary table (for digest) ───────────────────────────────

    def _build_signal_table(
        self,
        signals: list[dict[str, Any]],
        heading: str,
        accent: str,
        accent_bg: str,
    ) -> str:
        """Build a top-N signal summary table for the daily digest."""
        if not signals:
            return f"""\
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;margin-top:20px;">
    <tr><td style="padding:20px;">
      <p style="margin:0 0 8px 0;font-size:13px;font-weight:600;color:{_TEXT_MUTED};text-transform:uppercase;letter-spacing:1px;">{_esc(heading)}</p>
      <p style="margin:0;font-size:14px;color:{_TEXT_DIM};">No signals today.</p>
    </td></tr>
    </table>"""

        rows = ""
        for i, sig in enumerate(signals):
            ticker = _esc(str(sig.get("ticker", "?")))
            score = sig.get("composite_score", 0)
            confidence = sig.get("confidence", 0)
            conf_pct = round(confidence * 100) if confidence <= 1 else round(confidence)
            price = sig.get("price", 0)
            top_factor = sig.get("factors", {}).get("top_factor", "")
            border_bottom = f"border-bottom:1px solid {_CARD_BORDER};" if i < len(signals) - 1 else ""

            rows += f"""\
      <tr>
        <td style="padding:12px 16px;{border_bottom}">
          <span style="font-size:15px;font-weight:700;color:{_TEXT};">{ticker}</span>
          <span style="font-size:12px;color:{_TEXT_DIM};margin-left:8px;">${price:,.2f}</span>
        </td>
        <td align="center" style="padding:12px 8px;{border_bottom}">
          <span style="font-size:14px;font-weight:700;color:{accent};">{score:+.2f}</span>
        </td>
        <td align="center" style="padding:12px 8px;{border_bottom}">
          <span style="font-size:13px;color:{_TEXT_MUTED};">{conf_pct}%</span>
        </td>
        <td align="right" style="padding:12px 16px;{border_bottom}">
          <span style="display:inline-block;background-color:{accent_bg};color:{accent};font-size:11px;font-weight:600;padding:2px 8px;border-radius:4px;text-transform:capitalize;">{_esc(top_factor)}</span>
        </td>
      </tr>
"""

        return f"""\
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
           style="background-color:{_CARD};border:1px solid {_CARD_BORDER};border-radius:12px;overflow:hidden;margin-top:20px;">
    <tr><td style="padding:16px 20px 0 20px;">
      <p style="margin:0;font-size:13px;font-weight:600;color:{_TEXT_MUTED};text-transform:uppercase;letter-spacing:1px;">{_esc(heading)}</p>
    </td></tr>
    <tr><td style="padding:8px 4px 8px 4px;">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
      <!-- Header row -->
      <tr>
        <td style="padding:6px 16px;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid {_CARD_BORDER};">Ticker</td>
        <td align="center" style="padding:6px 8px;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid {_CARD_BORDER};">Score</td>
        <td align="center" style="padding:6px 8px;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid {_CARD_BORDER};">Conf</td>
        <td align="right" style="padding:6px 16px;font-size:11px;font-weight:600;color:{_TEXT_DIM};text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid {_CARD_BORDER};">Top Factor</td>
      </tr>
{rows}
      </table>
    </td></tr>
    </table>"""


# ── Module-level helpers ──────────────────────────────────────────────────────


def _esc(value: str) -> str:
    """HTML-escape user-supplied text to prevent injection."""
    return html.escape(str(value), quote=True)
