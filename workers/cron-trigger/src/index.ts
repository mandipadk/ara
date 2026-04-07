/**
 * Ara Cron Trigger Worker
 *
 * Runs every 5 minutes during market hours (Mon-Fri).
 * Serves dual purpose:
 * 1. Keeps Render free tier alive (prevents 15-min inactivity spin-down)
 * 2. Triggers the analysis pipeline by hitting POST /api/v1/trigger/poll
 *
 * Market hours awareness:
 * - Only triggers during 9:25 AM - 4:05 PM Eastern Time
 * - Skips US market holidays
 * - First trigger at 9:25 AM serves as warm-up (Render cold start ~30-60s)
 */

interface Env {
  RENDER_BACKEND_URL: string;
  API_SECRET_KEY: string;
  ENVIRONMENT: string;
}

/** US market holidays for 2026 (NYSE/NASDAQ closed) */
const MARKET_HOLIDAYS_2026: string[] = [
  "2026-01-01", // New Year's Day
  "2026-01-19", // Martin Luther King Jr. Day
  "2026-02-16", // Presidents' Day
  "2026-04-03", // Good Friday
  "2026-05-25", // Memorial Day
  "2026-06-19", // Juneteenth
  "2026-07-03", // Independence Day (observed)
  "2026-09-07", // Labor Day
  "2026-11-26", // Thanksgiving Day
  "2026-12-25", // Christmas Day
];

/** Early close days (market closes at 1:00 PM ET) */
const EARLY_CLOSE_2026: string[] = [
  "2026-11-27", // Day after Thanksgiving
  "2026-12-24", // Christmas Eve
];

/**
 * Get current time in US Eastern timezone
 */
function getEasternTime(now: Date): { hours: number; minutes: number; dateStr: string; dayOfWeek: number } {
  const eastern = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "numeric",
    minute: "numeric",
    hour12: false,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);

  const parts: Record<string, string> = {};
  for (const part of eastern) {
    parts[part.type] = part.value;
  }

  const hours = parseInt(parts.hour, 10);
  const minutes = parseInt(parts.minute, 10);
  const dateStr = `${parts.year}-${parts.month}-${parts.day}`;

  // Get day of week in ET
  const dayStr = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    weekday: "short",
  }).format(now);
  const dayMap: Record<string, number> = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  const dayOfWeek = dayMap[dayStr] ?? now.getUTCDay();

  return { hours, minutes, dateStr, dayOfWeek };
}

/**
 * Check if the market is currently open (or about to open)
 */
function isMarketTime(now: Date): { shouldTrigger: boolean; reason: string } {
  const { hours, minutes, dateStr, dayOfWeek } = getEasternTime(now);
  const timeMinutes = hours * 60 + minutes;

  // Weekend check
  if (dayOfWeek === 0 || dayOfWeek === 6) {
    return { shouldTrigger: false, reason: "weekend" };
  }

  // Holiday check
  if (MARKET_HOLIDAYS_2026.includes(dateStr)) {
    return { shouldTrigger: false, reason: `holiday: ${dateStr}` };
  }

  // Early close check
  const isEarlyClose = EARLY_CLOSE_2026.includes(dateStr);
  const marketCloseMinutes = isEarlyClose ? 13 * 60 + 5 : 16 * 60 + 5; // 1:05 PM or 4:05 PM ET

  // Market window: 9:25 AM - close time (5 min buffer on each side)
  const marketOpenMinutes = 9 * 60 + 25; // 9:25 AM ET (warm-up before 9:30 open)

  if (timeMinutes < marketOpenMinutes) {
    return { shouldTrigger: false, reason: `before market open (${hours}:${String(minutes).padStart(2, "0")} ET)` };
  }

  if (timeMinutes > marketCloseMinutes) {
    return { shouldTrigger: false, reason: `after market close (${hours}:${String(minutes).padStart(2, "0")} ET)` };
  }

  return { shouldTrigger: true, reason: `market hours (${hours}:${String(minutes).padStart(2, "0")} ET)` };
}

/**
 * Trigger the Render backend's polling pipeline
 */
async function triggerPoll(env: Env): Promise<{ status: number; body: string; latencyMs: number }> {
  const url = `${env.RENDER_BACKEND_URL}/api/v1/trigger/poll`;
  const start = Date.now();

  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": env.API_SECRET_KEY,
      "User-Agent": "Ara-CronTrigger/1.0",
    },
    // 90 second timeout to account for Render cold starts
    signal: AbortSignal.timeout(90_000),
  });

  const latencyMs = Date.now() - start;
  const body = await response.text();

  return { status: response.status, body, latencyMs };
}

/**
 * Check backend health (lighter than full poll trigger)
 */
async function checkHealth(env: Env): Promise<{ healthy: boolean; latencyMs: number; details: string }> {
  const url = `${env.RENDER_BACKEND_URL}/health`;
  const start = Date.now();

  try {
    const response = await fetch(url, {
      headers: { "User-Agent": "Ara-CronTrigger/1.0" },
      signal: AbortSignal.timeout(60_000),
    });
    const latencyMs = Date.now() - start;
    const body = await response.text();

    return {
      healthy: response.status === 200,
      latencyMs,
      details: body,
    };
  } catch (error) {
    const latencyMs = Date.now() - start;
    return {
      healthy: false,
      latencyMs,
      details: error instanceof Error ? error.message : "Unknown error",
    };
  }
}

export default {
  /**
   * Cron trigger handler — runs every 5 minutes during broad market window
   */
  async scheduled(event: ScheduledEvent, env: Env, ctx: ExecutionContext): Promise<void> {
    const now = new Date(event.scheduledTime);
    const { shouldTrigger, reason } = isMarketTime(now);

    if (!shouldTrigger) {
      // Outside market hours — skip silently to conserve resources
      // The cron schedule (*/5 13-21 UTC Mon-Fri) already limits when this runs,
      // but this code handles the precise ET market hours and holidays
      console.log(`[ara-cron] Skipping: ${reason}`);
      return;
    }

    console.log(`[ara-cron] Triggering poll: ${reason}`);

    try {
      const result = await triggerPoll(env);

      if (result.status === 200) {
        console.log(`[ara-cron] Poll triggered successfully (${result.latencyMs}ms): ${result.body}`);
      } else if (result.status === 409) {
        // Polling loop already running — this is fine, just a keepalive
        console.log(`[ara-cron] Polling loop already active (${result.latencyMs}ms)`);
      } else {
        console.error(`[ara-cron] Poll trigger failed: HTTP ${result.status} (${result.latencyMs}ms): ${result.body}`);

        // If the backend returned an error, do a health check
        const health = await checkHealth(env);
        if (!health.healthy) {
          console.error(`[ara-cron] Backend unhealthy: ${health.details} (${health.latencyMs}ms)`);
          // TODO: Send alert via webhook or email API when backend is down
        }
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Unknown error";
      console.error(`[ara-cron] Failed to reach backend: ${message}`);

      // Timeout likely means Render is cold-starting — this is expected for the first
      // trigger of the day. The next trigger in 5 minutes should succeed.
      if (message.includes("timeout") || message.includes("abort")) {
        console.log("[ara-cron] Likely cold start — will retry next cycle");
      }
    }
  },

  /**
   * HTTP handler — for manual testing and health checks of the Worker itself
   */
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (url.pathname === "/health") {
      const now = new Date();
      const { shouldTrigger, reason } = isMarketTime(now);
      const { hours, minutes, dateStr } = getEasternTime(now);

      return new Response(
        JSON.stringify({
          worker: "ara-cron-trigger",
          status: "ok",
          eastern_time: `${hours}:${String(minutes).padStart(2, "0")}`,
          eastern_date: dateStr,
          market_active: shouldTrigger,
          market_reason: reason,
          environment: env.ENVIRONMENT,
          backend_url: env.RENDER_BACKEND_URL,
        }),
        {
          headers: { "Content-Type": "application/json" },
        }
      );
    }

    // Manual trigger (for testing)
    if (url.pathname === "/trigger" && request.method === "POST") {
      try {
        const result = await triggerPoll(env);
        return new Response(
          JSON.stringify({
            triggered: true,
            backend_status: result.status,
            latency_ms: result.latencyMs,
            response: result.body,
          }),
          {
            headers: { "Content-Type": "application/json" },
          }
        );
      } catch (error) {
        return new Response(
          JSON.stringify({
            triggered: false,
            error: error instanceof Error ? error.message : "Unknown error",
          }),
          {
            status: 502,
            headers: { "Content-Type": "application/json" },
          }
        );
      }
    }

    return new Response("Ara Cron Trigger Worker", { status: 200 });
  },
};
