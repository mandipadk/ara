/**
 * Typed fetch wrapper for the Render backend API.
 * All admin actions and poll triggers go through here.
 */

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

export class ApiError extends Error {
  constructor(
    public status: number,
    public statusText: string,
    public body: unknown
  ) {
    super(`API Error ${status}: ${statusText}`);
    this.name = "ApiError";
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, headers = {}, signal } = options;

  const url = `${API_BASE_URL}${path}`;

  const res = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": process.env.NEXT_PUBLIC_API_KEY ?? "",
      ...headers,
    },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  });

  if (!res.ok) {
    let errorBody: unknown;
    try {
      errorBody = await res.json();
    } catch {
      errorBody = await res.text();
    }
    throw new ApiError(res.status, res.statusText, errorBody);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return res.json() as Promise<T>;
}

// ----- Metrics types -----

export interface SystemMetrics {
  uptime_seconds: number;
  memory_usage_mb: number;
  cpu_percent: number;
  request_count: number;
  last_poll_at: string;
  last_poll_duration_ms: number;
  signals_today: number;
  errors_today: number;
  latency_history: number[];
}

export interface ModelInfo {
  version: string;
  deployed_at: string;
  accuracy: number;
  available_versions: string[];
}

export interface AlertPreferences {
  email_enabled: boolean;
  confidence_threshold: number;
  email: string;
}

// ----- API methods -----

export const api = {
  /** Fetch system metrics */
  getMetrics(signal?: AbortSignal): Promise<SystemMetrics> {
    return request<SystemMetrics>("/api/v1/metrics", { signal });
  },

  /** Trigger a manual poll (admin) */
  triggerPoll(): Promise<{ status: string; message: string }> {
    return request("/api/v1/admin/trigger-poll", { method: "POST" });
  },

  /** Get model info */
  getModelInfo(): Promise<ModelInfo> {
    return request<ModelInfo>("/api/v1/admin/model");
  },

  /** Rollback model to a specific version */
  rollbackModel(version: string): Promise<{ status: string }> {
    return request("/api/v1/admin/model/rollback", {
      method: "POST",
      body: { version },
    });
  },

  /** Get alert preferences for the current user */
  getAlertPreferences(): Promise<AlertPreferences> {
    return request<AlertPreferences>("/api/v1/user/alerts");
  },

  /** Update alert preferences */
  updateAlertPreferences(prefs: Partial<AlertPreferences>): Promise<AlertPreferences> {
    return request<AlertPreferences>("/api/v1/user/alerts", {
      method: "PUT",
      body: prefs,
    });
  },

  /** Mark an error group as resolved */
  resolveError(errorId: string): Promise<{ status: string }> {
    return request(`/api/v1/errors/${errorId}/resolve`, { method: "POST" });
  },

  /** Mark an error group as ignored */
  ignoreError(errorId: string): Promise<{ status: string }> {
    return request(`/api/v1/errors/${errorId}/ignore`, { method: "POST" });
  },

  // ----- Government Contracts -----

  /** Fetch recent contract awards */
  getContracts(params?: {
    ticker?: string;
    agency?: string;
    limit?: number;
  }): Promise<ContractsResponse> {
    const searchParams = new URLSearchParams();
    if (params?.ticker) searchParams.set("ticker", params.ticker);
    if (params?.agency) searchParams.set("agency", params.agency);
    if (params?.limit) searchParams.set("limit", String(params.limit));
    const qs = searchParams.toString();
    return request<ContractsResponse>(
      `/api/v1/contracts${qs ? `?${qs}` : ""}`
    );
  },

  /** Fetch contract momentum scores */
  getContractMomentum(params?: {
    ticker?: string;
    limit?: number;
  }): Promise<MomentumResponse> {
    const searchParams = new URLSearchParams();
    if (params?.ticker) searchParams.set("ticker", params.ticker);
    if (params?.limit) searchParams.set("limit", String(params.limit));
    const qs = searchParams.toString();
    return request<MomentumResponse>(
      `/api/v1/contracts/momentum${qs ? `?${qs}` : ""}`
    );
  },

  /** Fetch contract leaders (tickers ranked by contract activity) */
  getContractLeaders(days?: number): Promise<LeadersResponse> {
    const qs = days ? `?days=${days}` : "";
    return request<LeadersResponse>(`/api/v1/contracts/leaders${qs}`);
  },

  /** Trigger a manual contract data refresh */
  triggerContractRefresh(): Promise<{ status: string }> {
    return request("/api/v1/contracts/refresh", { method: "POST" });
  },

  // ----- Sentiment -----

  /** Fetch sentiment summary for all tickers */
  getSentimentSummary(): Promise<SentimentSummaryResponse> {
    return request<SentimentSummaryResponse>("/api/v1/admin/sentiment-summary");
  },
};

// ----- Government Contracts types -----

export interface ContractAward {
  id: string;
  award_date: string;
  recipient: string;
  ticker: string | null;
  agency: string;
  sub_agency: string;
  amount: number;
  description: string;
  contract_type: string;
  impact_score: number;
  sam_gov_id: string;
}

export interface ContractsResponse {
  contracts: ContractAward[];
  total: number;
  period_value: number;
}

export interface MomentumEntry {
  ticker: string;
  company_name: string;
  sector: string;
  contract_count_30d: number;
  total_value_30d: number;
  contract_count_7d: number;
  total_value_7d: number;
  velocity: "accelerating" | "decelerating" | "steady";
  momentum_score: number;
}

export interface MomentumResponse {
  momentum: MomentumEntry[];
}

export interface LeaderEntry {
  ticker: string;
  company_name: string;
  sector: string;
  contract_count: number;
  total_value: number;
  top_agency: string;
  avg_impact_score: number;
}

export interface LeadersResponse {
  leaders: LeaderEntry[];
  top_agency: { name: string; count: number };
  period_days: number;
}

export interface AgencyBreakdown {
  agency: string;
  count: number;
  total_value: number;
}

// ----- Sentiment types -----

export interface SentimentFiling {
  title: string;
  date: string;
  sentiment_score: number;
}

export interface TickerSentiment {
  ticker: string;
  sentiment_z: number;
  filing_count: number;
  filings: SentimentFiling[];
}

export interface SentimentSummaryResponse {
  tickers: TickerSentiment[];
}
