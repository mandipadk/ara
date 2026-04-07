"use client";

import { useEffect, useState, useCallback, useMemo } from "react";
import {
  getSupabaseBrowserClient,
  subscribeToTable,
  type Signal,
} from "@/lib/supabase";

/** Mock signals for development — matches the Supabase `signals` schema. */
const MOCK_SIGNALS: Signal[] = [
  {
    id: 1,
    ticker: "AAPL",
    ts: new Date(Date.now() - 300_000).toISOString(),
    signal: "buy",
    composite_score: 2.15,
    confidence: 0.85,
    price: 198.45,
    factors: {
      trend: { value: 1.8, label: "Strong bullish trend" },
      momentum: { value: 1.2, label: "Bullish momentum" },
      volume: { value: 0.8, label: "Above-average volume" },
      volatility: { value: -0.5, label: "Normal volatility" },
      top_factor: "trend",
    },
    sector: "Information Technology",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 300_000).toISOString(),
  },
  {
    id: 2,
    ticker: "MSFT",
    ts: new Date(Date.now() - 600_000).toISOString(),
    signal: "buy",
    composite_score: 1.92,
    confidence: 0.82,
    price: 432.10,
    factors: {
      trend: { value: 1.6, label: "Strong bullish trend" },
      momentum: { value: 1.0, label: "Moderate bullish momentum" },
      volume: { value: 0.68, label: "Above-average volume" },
      top_factor: "trend",
    },
    sector: "Information Technology",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 600_000).toISOString(),
  },
  {
    id: 3,
    ticker: "TSLA",
    ts: new Date(Date.now() - 900_000).toISOString(),
    signal: "sell",
    composite_score: -1.85,
    confidence: 0.78,
    price: 245.30,
    factors: {
      trend: { value: -0.65, label: "Moderate bearish trend" },
      momentum: { value: -1.8, label: "Strong bearish momentum" },
      volume: { value: 0.9, label: "Above-average volume" },
      top_factor: "momentum",
    },
    sector: "Consumer Discretionary",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 900_000).toISOString(),
  },
  {
    id: 4,
    ticker: "NVDA",
    ts: new Date(Date.now() - 1_200_000).toISOString(),
    signal: "buy",
    composite_score: 2.45,
    confidence: 0.88,
    price: 875.50,
    factors: {
      trend: { value: 2.1, label: "Strong bullish trend" },
      momentum: { value: 1.5, label: "Strong bullish momentum" },
      volume: { value: 0.88, label: "Above-average volume" },
      top_factor: "trend",
    },
    sector: "Information Technology",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 1_200_000).toISOString(),
  },
  {
    id: 5,
    ticker: "JPM",
    ts: new Date(Date.now() - 1_500_000).toISOString(),
    signal: "buy",
    composite_score: 1.65,
    confidence: 0.72,
    price: 198.20,
    factors: {
      trend: { value: 0.6, label: "Moderate bullish trend" },
      momentum: { value: 1.2, label: "Bullish momentum" },
      volume: { value: 0.7, label: "Above-average volume" },
      top_factor: "momentum",
    },
    sector: "Financials",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 1_500_000).toISOString(),
  },
  {
    id: 6,
    ticker: "XOM",
    ts: new Date(Date.now() - 1_800_000).toISOString(),
    signal: "sell",
    composite_score: -1.72,
    confidence: 0.68,
    price: 112.40,
    factors: {
      trend: { value: -0.5, label: "Moderate bearish trend" },
      momentum: { value: -1.6, label: "Strong bearish momentum" },
      volume: { value: 0.45, label: "Average volume" },
      top_factor: "momentum",
    },
    sector: "Energy",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 1_800_000).toISOString(),
  },
  {
    id: 7,
    ticker: "LMT",
    ts: new Date(Date.now() - 2_100_000).toISOString(),
    signal: "buy",
    composite_score: 1.88,
    confidence: 0.80,
    price: 465.80,
    factors: {
      trend: { value: 0.7, label: "Moderate bullish trend" },
      momentum: { value: 0.65, label: "Moderate bullish momentum" },
      volume: { value: 0.72, label: "Above-average volume" },
      contract: { value: 1.9, label: "Strong contract activity" },
      top_factor: "contract",
    },
    sector: "Industrials",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 2_100_000).toISOString(),
  },
  {
    id: 8,
    ticker: "AMZN",
    ts: new Date(Date.now() - 2_400_000).toISOString(),
    signal: "buy",
    composite_score: 2.05,
    confidence: 0.84,
    price: 192.75,
    factors: {
      trend: { value: 1.85, label: "Strong bullish trend" },
      momentum: { value: 0.78, label: "Moderate bullish momentum" },
      volume: { value: 0.8, label: "Above-average volume" },
      top_factor: "trend",
    },
    sector: "Consumer Discretionary",
    regime: "bull",
    emailed: false,
    created_at: new Date(Date.now() - 2_400_000).toISOString(),
  },
];

interface UseSignalsOptions {
  signalType?: "buy" | "sell";
  confidenceLevel?: "high" | "medium" | "low";
  sector?: string;
  limit?: number;
}

export function useSignals(options: UseSignalsOptions = {}) {
  const { signalType, confidenceLevel, sector, limit = 50 } = options;
  const [signals, setSignals] = useState<Signal[]>(MOCK_SIGNALS);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const fetchInitial = useCallback(async () => {
    setIsLoading(true);
    try {
      const client = getSupabaseBrowserClient();
      let query = client
        .from("signals")
        .select("*")
        .order("created_at", { ascending: false })
        .limit(limit);

      if (signalType) {
        query = query.eq("signal", signalType);
      }
      if (sector) {
        query = query.eq("sector", sector);
      }

      const { data, error: fetchError } = await query;

      if (fetchError) {
        console.warn("Using mock signals:", fetchError.message);
        return;
      }

      if (data && data.length > 0) {
        setSignals(data as Signal[]);
      }
    } catch (err) {
      console.warn("Signals fetch failed, using mock data");
      setError(err instanceof Error ? err : new Error("Unknown error"));
    } finally {
      setIsLoading(false);
    }
  }, [signalType, sector, limit]);

  useEffect(() => {
    fetchInitial();

    const client = getSupabaseBrowserClient();
    const { unsubscribe } = subscribeToTable<Signal>(client, {
      table: "signals",
      event: "INSERT",
      onData: (payload) => {
        if (payload.new && typeof payload.new === "object" && "id" in payload.new) {
          const newSignal = payload.new as Signal;

          // Apply client-side filters
          if (signalType && newSignal.signal !== signalType) return;
          if (sector && newSignal.sector !== sector) return;

          setSignals((prev) => [newSignal, ...prev].slice(0, limit));
        }
      },
    });

    return () => {
      unsubscribe();
    };
  }, [fetchInitial, signalType, sector, limit]);

  const filteredSignals = useMemo(() => {
    let result = signals;

    if (confidenceLevel) {
      result = result.filter((s) => {
        if (confidenceLevel === "high") return s.confidence >= 0.75;
        if (confidenceLevel === "medium") return s.confidence >= 0.5 && s.confidence < 0.75;
        return s.confidence < 0.5;
      });
    }

    return result;
  }, [signals, confidenceLevel]);

  const buySignals = useMemo(
    () => filteredSignals.filter((s) => s.signal === "buy").slice(0, 5),
    [filteredSignals]
  );

  const sellSignals = useMemo(
    () => filteredSignals.filter((s) => s.signal === "sell").slice(0, 5),
    [filteredSignals]
  );

  return {
    signals: filteredSignals,
    buySignals,
    sellSignals,
    isLoading,
    error,
  };
}
