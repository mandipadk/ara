/**
 * D1 Worker Proxy client.
 * Fetches stock bars and analysis results from the Cloudflare D1 read proxy.
 */

const D1_PROXY_URL = process.env.NEXT_PUBLIC_D1_PROXY_URL ?? "";

export class D1Error extends Error {
  constructor(
    public status: number,
    message: string
  ) {
    super(message);
    this.name = "D1Error";
  }
}

// ----- Types -----

export interface StockBar {
  ticker: string;
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface AnalysisResult {
  ticker: string;
  company_name: string;
  sector: string;
  price: number;
  change_pct: number;
  composite_score: number;
  signal: "buy" | "sell" | "hold";
  confidence: number;
  trend_z: number;
  momentum_z: number;
  volume_z: number;
  volatility_z: number;
  contract_z: number;
  ml_z: number;
  computed_at: string;
}

export interface TickerDetail {
  ticker: string;
  company_name: string;
  sector: string;
  industry: string;
  market_cap: number;
  description: string;
}

// ----- Internal fetch helper -----

async function d1Fetch<T>(path: string, params?: Record<string, string>): Promise<T> {
  const url = new URL(`${D1_PROXY_URL}${path}`);
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      url.searchParams.set(key, value);
    });
  }

  const res = await fetch(url.toString(), {
    headers: {
      "Content-Type": "application/json",
    },
    next: { revalidate: 60 },
  });

  if (!res.ok) {
    const text = await res.text();
    throw new D1Error(res.status, text);
  }

  return res.json() as Promise<T>;
}

// ----- Query methods -----

export const d1 = {
  /** Get stock bars for a ticker (OHLCV data for charting) */
  getStockBars(
    ticker: string,
    opts?: { days?: number; interval?: string }
  ): Promise<StockBar[]> {
    const params: Record<string, string> = {};
    if (opts?.days) params.days = String(opts.days);
    if (opts?.interval) params.interval = opts.interval;
    return d1Fetch<StockBar[]>(`/api/bars/${ticker}`, params);
  },

  /** Get latest analysis results for all stocks */
  getAnalysisResults(opts?: {
    limit?: number;
    offset?: number;
    sort_by?: string;
    sort_dir?: "asc" | "desc";
    sector?: string;
    signal?: string;
  }): Promise<{ results: AnalysisResult[]; total: number }> {
    const params: Record<string, string> = {};
    if (opts?.limit) params.limit = String(opts.limit);
    if (opts?.offset) params.offset = String(opts.offset);
    if (opts?.sort_by) params.sort_by = opts.sort_by;
    if (opts?.sort_dir) params.sort_dir = opts.sort_dir;
    if (opts?.sector) params.sector = opts.sector;
    if (opts?.signal) params.signal = opts.signal;
    return d1Fetch("/api/analysis", params);
  },

  /** Get analysis result for a single ticker */
  getTickerAnalysis(ticker: string): Promise<AnalysisResult> {
    return d1Fetch<AnalysisResult>(`/api/analysis/${ticker}`);
  },

  /** Get ticker detail info */
  getTickerDetail(ticker: string): Promise<TickerDetail> {
    return d1Fetch<TickerDetail>(`/api/tickers/${ticker}`);
  },

  /** Search tickers by name or symbol */
  searchTickers(query: string, limit = 20): Promise<TickerDetail[]> {
    return d1Fetch<TickerDetail[]>("/api/tickers/search", {
      q: query,
      limit: String(limit),
    });
  },
};
