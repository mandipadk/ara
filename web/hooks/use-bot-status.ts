"use client";

import { useEffect, useState, useMemo, useCallback } from "react";
import {
  getSupabaseBrowserClient,
  subscribeToTable,
  type BotStatus,
} from "@/lib/supabase";

/** Mock bot status for development when Supabase is not connected */
const MOCK_BOT_STATUS: BotStatus = {
  id: 1,
  last_poll_at: new Date(Date.now() - 120_000).toISOString(),
  last_poll_duration_ms: 4500,
  polling_active: true,
  model_version: "v2.1.0",
  signals_today: 14,
  errors_today: 0,
  restart_count: 0,
  market_regime: "bull",
  data_source: "alpaca",
  updated_at: new Date().toISOString(),
};

export function useBotStatus() {
  const [botStatus, setBotStatus] = useState<BotStatus | null>(MOCK_BOT_STATUS);
  const [error, setError] = useState<Error | null>(null);

  const fetchInitial = useCallback(async () => {
    try {
      const client = getSupabaseBrowserClient();
      const { data, error: fetchError } = await client
        .from("bot_status")
        .select("*")
        .limit(1)
        .single();

      if (fetchError) {
        // Use mock data in development
        console.warn("Using mock bot status:", fetchError.message);
        setBotStatus(MOCK_BOT_STATUS);
        return;
      }

      if (data) {
        setBotStatus(data as BotStatus);
      }
    } catch (err) {
      console.warn("Bot status fetch failed, using mock data");
      setBotStatus(MOCK_BOT_STATUS);
      setError(err instanceof Error ? err : new Error("Unknown error"));
    }
  }, []);

  useEffect(() => {
    fetchInitial();

    const client = getSupabaseBrowserClient();
    const { unsubscribe } = subscribeToTable<BotStatus>(client, {
      table: "bot_status",
      event: "UPDATE",
      onData: (payload) => {
        if (payload.new && typeof payload.new === "object" && "id" in payload.new) {
          setBotStatus(payload.new as BotStatus);
        }
      },
    });

    return () => {
      unsubscribe();
    };
  }, [fetchInitial]);

  const isActive = useMemo(() => {
    if (!botStatus) return false;
    // Consider active if polling is active AND last poll was within 15 min
    if (!botStatus.polling_active) return false;
    if (!botStatus.last_poll_at) return false;
    const msSincePoll = Date.now() - new Date(botStatus.last_poll_at).getTime();
    return msSincePoll < 15 * 60 * 1000; // 15 minutes
  }, [botStatus]);

  const timeSinceLastPoll = useMemo(() => {
    if (!botStatus?.last_poll_at) return null;
    return Date.now() - new Date(botStatus.last_poll_at).getTime();
  }, [botStatus?.last_poll_at]);

  return {
    botStatus,
    isActive,
    timeSinceLastPoll,
    error,
  };
}
