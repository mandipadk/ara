"use client";

import { useEffect, useState, useCallback, useMemo } from "react";
import {
  getSupabaseBrowserClient,
  subscribeToTable,
  type AnalysisSnapshot,
} from "@/lib/supabase";
import { d1, type StockBar } from "@/lib/d1";

/** Mock stock data for development — matches the Supabase `analysis_snapshots` schema. */
const MOCK_STOCKS: AnalysisSnapshot[] = (() => {
  const tickers = [
    "AAPL", "MSFT", "GOOGL", "AMZN", "NVDA", "META", "TSLA", "BRK.B", "JPM", "V",
    "UNH", "XOM", "JNJ", "WMT", "PG", "MA", "HD", "CVX", "MRK", "ABBV",
    "LLY", "PEP", "KO", "COST", "AVGO", "TMO", "MCD", "ACN", "LIN", "ABT",
  ];
  const sectors = [
    "Information Technology", "Information Technology", "Communication Services",
    "Consumer Discretionary", "Information Technology", "Communication Services",
    "Consumer Discretionary", "Financials", "Financials", "Financials",
    "Health Care", "Energy", "Health Care", "Consumer Staples", "Consumer Staples",
    "Financials", "Consumer Discretionary", "Energy", "Health Care", "Health Care",
    "Health Care", "Consumer Staples", "Consumer Staples", "Consumer Staples",
    "Information Technology", "Health Care", "Consumer Discretionary",
    "Information Technology", "Materials", "Health Care",
  ];

  return tickers.map((ticker, i) => {
    const price = 50 + Math.random() * 900;
    const changePct = (Math.random() - 0.5) * 8;
    const compositeScore = (Math.random() - 0.5) * 4;
    const confidence = 0.35 + Math.random() * 0.55;
    const signal: "buy" | "sell" | "hold" =
      compositeScore > 1.5 ? "buy" : compositeScore < -1.5 ? "sell" : "hold";

    return {
      ticker,
      sector: sectors[i],
      price: Math.round(price * 100) / 100,
      change_pct: Math.round(changePct * 100) / 100,
      composite_score: Math.round(compositeScore * 1000) / 1000,
      signal,
      confidence: Math.round(confidence * 100) / 100,
      trend_z: Math.round((Math.random() - 0.5) * 4 * 100) / 100,
      momentum_z: Math.round((Math.random() - 0.5) * 4 * 100) / 100,
      volume_z: Math.round((Math.random() - 0.5) * 4 * 100) / 100,
      volatility_z: Math.round((Math.random() - 0.5) * 4 * 100) / 100,
      contract_z: 0,
      ml_z: 0,
      updated_at: new Date().toISOString(),
    };
  });
})();

export function useStocks() {
  const [stocks, setStocks] = useState<AnalysisSnapshot[]>(MOCK_STOCKS);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const fetchInitial = useCallback(async () => {
    setIsLoading(true);
    try {
      const client = getSupabaseBrowserClient();
      const { data, error: fetchError } = await client
        .from("analysis_snapshots")
        .select("*")
        .order("composite_score", { ascending: false })
        .limit(500);

      if (fetchError) {
        console.warn("Using mock stocks:", fetchError.message);
        return;
      }

      if (data && data.length > 0) {
        setStocks(data as AnalysisSnapshot[]);
      }
    } catch (err) {
      console.warn("Stocks fetch failed, using mock data");
      setError(err instanceof Error ? err : new Error("Unknown error"));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchInitial();

    const client = getSupabaseBrowserClient();
    const { unsubscribe } = subscribeToTable<AnalysisSnapshot>(client, {
      table: "analysis_snapshots",
      event: "UPDATE",
      onData: (payload) => {
        if (payload.new && typeof payload.new === "object" && "ticker" in payload.new) {
          const updated = payload.new as AnalysisSnapshot;
          setStocks((prev) =>
            prev.map((s) => (s.ticker === updated.ticker ? updated : s))
          );
        }
      },
    });

    return () => {
      unsubscribe();
    };
  }, [fetchInitial]);

  return {
    stocks,
    isLoading,
    error,
  };
}

export function useStockBars(ticker: string, days = 90) {
  const [bars, setBars] = useState<StockBar[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function fetchBars() {
      setIsLoading(true);
      try {
        const data = await d1.getStockBars(ticker, { days });
        if (!cancelled) {
          setBars(data);
        }
      } catch (err) {
        if (!cancelled) {
          // Generate mock bars for development
          const mockBars: StockBar[] = [];
          const basePrice = 100 + Math.random() * 300;
          const now = Date.now();
          for (let i = days; i >= 0; i--) {
            const date = new Date(now - i * 86400000);
            const open = basePrice + (Math.random() - 0.5) * 20;
            const close = open + (Math.random() - 0.5) * 10;
            const high = Math.max(open, close) + Math.random() * 5;
            const low = Math.min(open, close) - Math.random() * 5;
            mockBars.push({
              ticker,
              timestamp: date.toISOString(),
              open: Math.round(open * 100) / 100,
              high: Math.round(high * 100) / 100,
              low: Math.round(low * 100) / 100,
              close: Math.round(close * 100) / 100,
              volume: Math.round(1000000 + Math.random() * 50000000),
            });
          }
          setBars(mockBars);
          setError(err instanceof Error ? err : new Error("Unknown error"));
        }
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    fetchBars();

    return () => {
      cancelled = true;
    };
  }, [ticker, days]);

  return { bars, isLoading, error };
}

export function useStockDetail(ticker: string) {
  const { stocks } = useStocks();

  const stock = useMemo(
    () => stocks.find((s) => s.ticker === ticker) ?? null,
    [stocks, ticker]
  );

  return { stock };
}
