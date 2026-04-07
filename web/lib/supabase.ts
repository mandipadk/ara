import { createBrowserClient } from "@supabase/ssr";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import type { RealtimeChannel, RealtimePostgresChangesPayload } from "@supabase/supabase-js";

// ----- Types for our database tables -----

export interface Signal {
  [key: string]: unknown;
  id: number;
  ticker: string;
  ts: string;
  signal: "buy" | "sell";
  composite_score: number;
  confidence: number;
  factors: Record<string, unknown>;
  sector: string;
  emailed: boolean;
  created_at: string;
  /** Convenience alias — derived from composite_score for display. */
  price?: number;
  regime?: string;
}

/** Helper getters so UI code stays clean. */
export function signalScore(s: Signal): number {
  return s.composite_score;
}
export function signalType(s: Signal): "buy" | "sell" {
  return s.signal;
}

export interface BotStatus {
  [key: string]: unknown;
  id: number;
  last_poll_at: string | null;
  last_poll_duration_ms: number | null;
  polling_active: boolean;
  model_version: string;
  signals_today: number;
  errors_today: number;
  restart_count: number;
  market_regime: "bull" | "bear" | "sideways" | "unknown";
  data_source: "alpaca" | "yfinance" | "none";
  updated_at: string;
}

export interface AnalysisSnapshot {
  [key: string]: unknown;
  ticker: string;
  composite_score: number;
  confidence: number;
  signal: "buy" | "sell" | "hold";
  trend_z: number;
  momentum_z: number;
  volume_z: number;
  volatility_z: number;
  contract_z: number;
  ml_z: number;
  price: number | null;
  change_pct: number | null;
  sector: string | null;
  updated_at: string;
}

export interface ErrorGroup {
  id: string;
  error_type: string;
  message: string;
  count: number;
  first_seen: string;
  last_seen: string;
  status: "open" | "resolved" | "ignored";
  severity: "critical" | "error" | "warning" | "info";
  sample_traceback: string;
}

export interface ErrorEvent {
  id: string;
  group_id: number;
  timestamp: string;
  traceback: string;
  context: Record<string, unknown>;
  request_id: string | null;
}

export interface Database {
  public: {
    Tables: {
      signals: { Row: Signal };
      bot_status: { Row: BotStatus };
      analysis_snapshots: { Row: AnalysisSnapshot };
      error_groups: { Row: ErrorGroup };
      error_events: { Row: ErrorEvent };
    };
  };
}

// ----- Browser client (for client components) -----

let browserClient: SupabaseClient | null = null;

export function getSupabaseBrowserClient(): SupabaseClient {
  if (browserClient) return browserClient;

  browserClient = createBrowserClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!
  );

  return browserClient;
}

// ----- Server client (for server components / API routes) -----

export function getSupabaseServerClient(): SupabaseClient {
  return createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.SUPABASE_SERVICE_ROLE_KEY!,
    {
      auth: {
        autoRefreshToken: false,
        persistSession: false,
      },
    }
  );
}

// ----- Realtime subscription helpers -----

export type ChangeEvent = "INSERT" | "UPDATE" | "DELETE" | "*";

interface SubscriptionOptions<T extends { [key: string]: any }> {
  table: string;
  event?: ChangeEvent;
  filter?: string;
  onData: (payload: RealtimePostgresChangesPayload<T>) => void;
}

/**
 * Subscribe to Postgres changes on a table.
 * Returns a cleanup function to unsubscribe.
 */
export function subscribeToTable<T extends { [key: string]: any }>(
  client: SupabaseClient,
  options: SubscriptionOptions<T>
): { channel: RealtimeChannel; unsubscribe: () => void } {
  const { table, event = "*", filter, onData } = options;

  const channelName = `realtime:${table}:${event}:${filter ?? "all"}`;

  const channel = client.channel(channelName);

  const subscriptionFilter: {
    event: string;
    schema: string;
    table: string;
    filter?: string;
  } = {
    event,
    schema: "public",
    table,
  };

  if (filter) {
    subscriptionFilter.filter = filter;
  }

  channel.on(
    "postgres_changes" as never,
    subscriptionFilter as never,
    onData as never
  );

  channel.subscribe();

  return {
    channel,
    unsubscribe: () => {
      client.removeChannel(channel);
    },
  };
}
