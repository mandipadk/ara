"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

// ── Types ─────────────────────────────────────────────────────────────────

export interface RegimeEntry {
  regime: "bull" | "bear" | "sideways";
  confidence: number;
  startDate: string;
  endDate: string;
}

export interface FactorPerformance {
  factor: string;
  avgContribution: number;
  winRate: number;
  signalCount: number;
}

export interface ScoreDistributionBin {
  bin: string;
  count: number;
  label: string;
}

export interface TopMover {
  ticker: string;
  previousScore: number;
  currentScore: number;
  delta: number;
}

export interface CorrelationEntry {
  row: string;
  col: string;
  value: number;
}

export interface SignalAccuracy {
  winRate: number;
  totalSignals: number;
  profitableSignals: number;
}

// ── Mock Data ─────────────────────────────────────────────────────────────

const MOCK_REGIME_HISTORY: RegimeEntry[] = [
  {
    regime: "sideways",
    confidence: 0.62,
    startDate: "2026-03-07",
    endDate: "2026-03-14",
  },
  {
    regime: "bear",
    confidence: 0.74,
    startDate: "2026-03-14",
    endDate: "2026-03-22",
  },
  {
    regime: "sideways",
    confidence: 0.58,
    startDate: "2026-03-22",
    endDate: "2026-03-28",
  },
  {
    regime: "bull",
    confidence: 0.81,
    startDate: "2026-03-28",
    endDate: "2026-04-06",
  },
];

const MOCK_FACTOR_PERFORMANCE: FactorPerformance[] = [
  { factor: "trend", avgContribution: 0.42, winRate: 0.71, signalCount: 128 },
  { factor: "momentum", avgContribution: 0.35, winRate: 0.65, signalCount: 115 },
  { factor: "volume", avgContribution: 0.18, winRate: 0.58, signalCount: 97 },
  { factor: "volatility", avgContribution: 0.22, winRate: 0.61, signalCount: 103 },
  { factor: "contract", avgContribution: 0.31, winRate: 0.68, signalCount: 42 },
  { factor: "ml", avgContribution: 0.0, winRate: 0.0, signalCount: 0 },
];

const MOCK_SCORE_DISTRIBUTION: ScoreDistributionBin[] = [
  { bin: "< -2", count: 12, label: "Strong Sell" },
  { bin: "-2 to -1", count: 38, label: "Sell" },
  { bin: "-1 to 0", count: 156, label: "Weak Sell" },
  { bin: "0 to 1", count: 168, label: "Weak Buy" },
  { bin: "1 to 2", count: 45, label: "Buy" },
  { bin: "> 2", count: 18, label: "Strong Buy" },
];

const MOCK_TOP_MOVERS: TopMover[] = [
  { ticker: "NVDA", previousScore: 1.2, currentScore: 2.45, delta: 1.25 },
  { ticker: "AMZN", previousScore: 0.85, currentScore: 2.05, delta: 1.2 },
  { ticker: "LMT", previousScore: 0.72, currentScore: 1.88, delta: 1.16 },
  { ticker: "AAPL", previousScore: 1.3, currentScore: 2.15, delta: 0.85 },
  { ticker: "JPM", previousScore: 0.9, currentScore: 1.65, delta: 0.75 },
  { ticker: "XOM", previousScore: -0.6, currentScore: -1.72, delta: -1.12 },
  { ticker: "TSLA", previousScore: -0.45, currentScore: -1.85, delta: -1.4 },
  { ticker: "META", previousScore: 0.3, currentScore: -0.62, delta: -0.92 },
  { ticker: "INTC", previousScore: -0.1, currentScore: -0.95, delta: -0.85 },
  { ticker: "BA", previousScore: 0.15, currentScore: -0.55, delta: -0.7 },
];

const MOCK_CORRELATION_MATRIX: CorrelationEntry[] = [
  // Row: trend
  { row: "trend", col: "trend", value: 1.0 },
  { row: "trend", col: "momentum", value: 0.72 },
  { row: "trend", col: "volume", value: 0.35 },
  { row: "trend", col: "volatility", value: -0.28 },
  { row: "trend", col: "contract", value: 0.15 },
  { row: "trend", col: "ml", value: 0.0 },
  // Row: momentum
  { row: "momentum", col: "trend", value: 0.72 },
  { row: "momentum", col: "momentum", value: 1.0 },
  { row: "momentum", col: "volume", value: 0.48 },
  { row: "momentum", col: "volatility", value: -0.18 },
  { row: "momentum", col: "contract", value: 0.1 },
  { row: "momentum", col: "ml", value: 0.0 },
  // Row: volume
  { row: "volume", col: "trend", value: 0.35 },
  { row: "volume", col: "momentum", value: 0.48 },
  { row: "volume", col: "volume", value: 1.0 },
  { row: "volume", col: "volatility", value: 0.22 },
  { row: "volume", col: "contract", value: 0.08 },
  { row: "volume", col: "ml", value: 0.0 },
  // Row: volatility
  { row: "volatility", col: "trend", value: -0.28 },
  { row: "volatility", col: "momentum", value: -0.18 },
  { row: "volatility", col: "volume", value: 0.22 },
  { row: "volatility", col: "volatility", value: 1.0 },
  { row: "volatility", col: "contract", value: -0.05 },
  { row: "volatility", col: "ml", value: 0.0 },
  // Row: contract
  { row: "contract", col: "trend", value: 0.15 },
  { row: "contract", col: "momentum", value: 0.1 },
  { row: "contract", col: "volume", value: 0.08 },
  { row: "contract", col: "volatility", value: -0.05 },
  { row: "contract", col: "contract", value: 1.0 },
  { row: "contract", col: "ml", value: 0.0 },
  // Row: ml
  { row: "ml", col: "trend", value: 0.0 },
  { row: "ml", col: "momentum", value: 0.0 },
  { row: "ml", col: "volume", value: 0.0 },
  { row: "ml", col: "volatility", value: 0.0 },
  { row: "ml", col: "contract", value: 0.0 },
  { row: "ml", col: "ml", value: 1.0 },
];

const MOCK_SIGNAL_ACCURACY: SignalAccuracy = {
  winRate: 0.67,
  totalSignals: 243,
  profitableSignals: 163,
};

// ── Hooks ─────────────────────────────────────────────────────────────────

export function useRegimeHistory() {
  const query = useQuery<RegimeEntry[]>({
    queryKey: ["analysis", "regime-history"],
    queryFn: async () => {
      // In production, fetch from API
      return MOCK_REGIME_HISTORY;
    },
    staleTime: 60_000,
  });

  return {
    regimeHistory: query.data ?? MOCK_REGIME_HISTORY,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useFactorPerformance() {
  const query = useQuery<FactorPerformance[]>({
    queryKey: ["analysis", "factor-performance"],
    queryFn: async () => {
      return MOCK_FACTOR_PERFORMANCE;
    },
    staleTime: 60_000,
  });

  return {
    factorPerformance: query.data ?? MOCK_FACTOR_PERFORMANCE,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useScoreDistribution() {
  const query = useQuery<ScoreDistributionBin[]>({
    queryKey: ["analysis", "score-distribution"],
    queryFn: async () => {
      return MOCK_SCORE_DISTRIBUTION;
    },
    staleTime: 60_000,
  });

  return {
    distribution: query.data ?? MOCK_SCORE_DISTRIBUTION,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useTopMovers() {
  const query = useQuery<TopMover[]>({
    queryKey: ["analysis", "top-movers"],
    queryFn: async () => {
      return MOCK_TOP_MOVERS;
    },
    staleTime: 60_000,
  });

  return {
    topMovers: query.data ?? MOCK_TOP_MOVERS,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useCorrelationMatrix() {
  const query = useQuery<CorrelationEntry[]>({
    queryKey: ["analysis", "correlation-matrix"],
    queryFn: async () => {
      return MOCK_CORRELATION_MATRIX;
    },
    staleTime: 60_000,
  });

  return {
    correlations: query.data ?? MOCK_CORRELATION_MATRIX,
    isLoading: query.isLoading,
    error: query.error,
  };
}

export function useSignalAccuracy() {
  const query = useQuery<SignalAccuracy>({
    queryKey: ["analysis", "signal-accuracy"],
    queryFn: async () => {
      return MOCK_SIGNAL_ACCURACY;
    },
    staleTime: 60_000,
  });

  return {
    accuracy: query.data ?? MOCK_SIGNAL_ACCURACY,
    isLoading: query.isLoading,
    error: query.error,
  };
}
