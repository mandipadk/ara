/**
 * Ara D1 Read Proxy Worker
 *
 * Provides authenticated read access to Cloudflare D1 for the Vercel frontend.
 * The frontend calls this Worker to fetch stock bars, analysis results, and
 * contract data. This works 24/7 even when the Render backend is sleeping.
 *
 * IMPORTANT: This Worker only handles READ operations. The Render backend
 * writes to D1 directly via the Cloudflare REST API.
 *
 * Security: All requests must include a valid API key in the X-API-Key header.
 * The Worker logic is kept razor-thin to stay within the 10ms CPU time limit
 * on the Cloudflare free plan.
 */

interface Env {
  DB: D1Database;
  API_SECRET_KEY: string;
  ENVIRONMENT: string;
}

/** CORS headers for Vercel frontend */
const CORS_HEADERS: Record<string, string> = {
  "Access-Control-Allow-Origin": "*", // Tighten to specific Vercel URL in production
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, X-API-Key",
  "Access-Control-Max-Age": "86400",
};

/** Validate API key from request headers */
function authenticate(request: Request, env: Env): boolean {
  const apiKey = request.headers.get("X-API-Key");
  return apiKey === env.API_SECRET_KEY;
}

/** Create JSON response with CORS headers */
function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json",
      ...CORS_HEADERS,
    },
  });
}

/** Error response helper */
function errorResponse(message: string, status: number): Response {
  return jsonResponse({ error: message }, status);
}

/**
 * GET /api/bars?ticker=AAPL&start=1712000000&end=1712100000&limit=100
 * Fetch stock bars for a specific ticker within a time range
 */
async function handleGetBars(url: URL, db: D1Database): Promise<Response> {
  const ticker = url.searchParams.get("ticker");
  const start = url.searchParams.get("start");
  const end = url.searchParams.get("end");
  const limit = Math.min(parseInt(url.searchParams.get("limit") || "500", 10), 5000);

  if (!ticker) {
    return errorResponse("Missing required parameter: ticker", 400);
  }

  let sql = "SELECT * FROM stock_bars WHERE ticker = ?1";
  const params: (string | number)[] = [ticker.toUpperCase()];
  let paramIdx = 2;

  if (start) {
    sql += ` AND ts >= ?${paramIdx}`;
    params.push(parseInt(start, 10));
    paramIdx++;
  }

  if (end) {
    sql += ` AND ts <= ?${paramIdx}`;
    params.push(parseInt(end, 10));
    paramIdx++;
  }

  sql += ` ORDER BY ts DESC LIMIT ?${paramIdx}`;
  params.push(limit);

  const result = await db.prepare(sql).bind(...params).all();
  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/bars/latest?tickers=AAPL,MSFT,GOOGL
 * Fetch the latest bar for multiple tickers (for the stock grid)
 */
async function handleGetLatestBars(url: URL, db: D1Database): Promise<Response> {
  const tickersParam = url.searchParams.get("tickers");

  if (!tickersParam) {
    // Return latest bar for ALL tickers (up to 600)
    const result = await db
      .prepare(
        `SELECT b.* FROM stock_bars b
         INNER JOIN (
           SELECT ticker, MAX(ts) as max_ts FROM stock_bars GROUP BY ticker
         ) latest ON b.ticker = latest.ticker AND b.ts = latest.max_ts
         ORDER BY b.ticker
         LIMIT 600`
      )
      .all();
    return jsonResponse({ data: result.results, meta: { count: result.results.length } });
  }

  const tickers = tickersParam
    .split(",")
    .map((t) => t.trim().toUpperCase())
    .filter(Boolean)
    .slice(0, 100); // Cap at 100 tickers per request

  if (tickers.length === 0) {
    return errorResponse("No valid tickers provided", 400);
  }

  // Build parameterized query for multiple tickers
  const placeholders = tickers.map((_, i) => `?${i + 1}`).join(",");
  const result = await db
    .prepare(
      `SELECT b.* FROM stock_bars b
       INNER JOIN (
         SELECT ticker, MAX(ts) as max_ts FROM stock_bars
         WHERE ticker IN (${placeholders})
         GROUP BY ticker
       ) latest ON b.ticker = latest.ticker AND b.ts = latest.max_ts
       ORDER BY b.ticker`
    )
    .bind(...tickers)
    .all();

  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/analysis?ticker=AAPL&start=1712000000&limit=50
 * Fetch analysis results for a specific ticker
 */
async function handleGetAnalysis(url: URL, db: D1Database): Promise<Response> {
  const ticker = url.searchParams.get("ticker");
  const start = url.searchParams.get("start");
  const limit = Math.min(parseInt(url.searchParams.get("limit") || "100", 10), 1000);

  if (!ticker) {
    return errorResponse("Missing required parameter: ticker", 400);
  }

  let sql = "SELECT * FROM analysis_results WHERE ticker = ?1";
  const params: (string | number)[] = [ticker.toUpperCase()];

  if (start) {
    sql += " AND ts >= ?2";
    params.push(parseInt(start, 10));
  }

  sql += ` ORDER BY ts DESC LIMIT ?${params.length + 1}`;
  params.push(limit);

  const result = await db.prepare(sql).bind(...params).all();
  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/analysis/latest
 * Fetch the latest analysis result for all tickers (for the stock grid overlay)
 */
async function handleGetLatestAnalysis(db: D1Database): Promise<Response> {
  const result = await db
    .prepare(
      `SELECT a.* FROM analysis_results a
       INNER JOIN (
         SELECT ticker, MAX(ts) as max_ts FROM analysis_results GROUP BY ticker
       ) latest ON a.ticker = latest.ticker AND a.ts = latest.max_ts
       ORDER BY a.composite_score DESC
       LIMIT 600`
    )
    .all();

  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/contracts?ticker=LMT&limit=50
 * Fetch government contract data
 */
async function handleGetContracts(url: URL, db: D1Database): Promise<Response> {
  const ticker = url.searchParams.get("ticker");
  const limit = Math.min(parseInt(url.searchParams.get("limit") || "50", 10), 500);

  let sql: string;
  const params: (string | number)[] = [];

  if (ticker) {
    sql = "SELECT * FROM gov_contracts WHERE ticker = ?1 ORDER BY award_date DESC LIMIT ?2";
    params.push(ticker.toUpperCase(), limit);
  } else {
    sql = "SELECT * FROM gov_contracts ORDER BY fetched_at DESC LIMIT ?1";
    params.push(limit);
  }

  const result = await db.prepare(sql).bind(...params).all();
  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/contracts/momentum
 * Fetch contract momentum rankings
 */
async function handleGetContractMomentum(db: D1Database): Promise<Response> {
  const result = await db
    .prepare(
      `SELECT * FROM contract_momentum
       WHERE velocity > 0
       ORDER BY velocity DESC
       LIMIT 50`
    )
    .all();

  return jsonResponse({ data: result.results, meta: { count: result.results.length } });
}

/**
 * GET /api/stats
 * Quick stats about the database (row counts, date ranges)
 */
async function handleGetStats(db: D1Database): Promise<Response> {
  const [barsCount, analysisCount, contractsCount, oldestBar, newestBar] = await Promise.all([
    db.prepare("SELECT COUNT(*) as count FROM stock_bars").first<{ count: number }>(),
    db.prepare("SELECT COUNT(*) as count FROM analysis_results").first<{ count: number }>(),
    db.prepare("SELECT COUNT(*) as count FROM gov_contracts").first<{ count: number }>(),
    db.prepare("SELECT MIN(ts) as ts FROM stock_bars").first<{ ts: number | null }>(),
    db.prepare("SELECT MAX(ts) as ts FROM stock_bars").first<{ ts: number | null }>(),
  ]);

  return jsonResponse({
    bars: barsCount?.count ?? 0,
    analysis_results: analysisCount?.count ?? 0,
    contracts: contractsCount?.count ?? 0,
    oldest_bar: oldestBar?.ts ? new Date(oldestBar.ts * 1000).toISOString() : null,
    newest_bar: newestBar?.ts ? new Date(newestBar.ts * 1000).toISOString() : null,
  });
}

/** Route requests to handlers */
async function handleRequest(request: Request, env: Env): Promise<Response> {
  const url = new URL(request.url);
  const path = url.pathname;

  // Health check (no auth required)
  if (path === "/health") {
    return jsonResponse({ worker: "ara-d1-proxy", status: "ok", environment: env.ENVIRONMENT });
  }

  // CORS preflight
  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  // All other routes require authentication
  if (!authenticate(request, env)) {
    return errorResponse("Unauthorized", 401);
  }

  // Only GET requests allowed (this is a read-only proxy)
  if (request.method !== "GET") {
    return errorResponse("Method not allowed. This proxy only supports GET requests.", 405);
  }

  // Route to handlers
  switch (true) {
    case path === "/api/bars":
      return handleGetBars(url, env.DB);

    case path === "/api/bars/latest":
      return handleGetLatestBars(url, env.DB);

    case path === "/api/analysis" && !path.includes("/latest"):
      return handleGetAnalysis(url, env.DB);

    case path === "/api/analysis/latest":
      return handleGetLatestAnalysis(env.DB);

    case path === "/api/contracts" && !path.includes("/momentum"):
      return handleGetContracts(url, env.DB);

    case path === "/api/contracts/momentum":
      return handleGetContractMomentum(env.DB);

    case path === "/api/stats":
      return handleGetStats(env.DB);

    default:
      return errorResponse(`Unknown endpoint: ${path}`, 404);
  }
}

export default {
  fetch: handleRequest,
};
