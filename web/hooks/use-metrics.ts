"use client";

import { useQuery } from "@tanstack/react-query";
import { api, type SystemMetrics } from "@/lib/api";

/** Mock metrics for development */
const MOCK_METRICS: SystemMetrics = {
  uptime_seconds: 172800,
  memory_usage_mb: 256,
  cpu_percent: 12.5,
  request_count: 4523,
  last_poll_at: new Date(Date.now() - 120_000).toISOString(),
  last_poll_duration_ms: 3400,
  signals_today: 14,
  errors_today: 0,
  latency_history: Array.from({ length: 50 }, () =>
    Math.round(200 + Math.random() * 300)
  ),
};

export function useMetrics() {
  const query = useQuery<SystemMetrics>({
    queryKey: ["metrics"],
    queryFn: async ({ signal }) => {
      try {
        return await api.getMetrics(signal);
      } catch {
        // Return mock data in development
        return MOCK_METRICS;
      }
    },
    refetchInterval: 30_000, // 30 seconds
    staleTime: 15_000,
  });

  return {
    metrics: query.data ?? MOCK_METRICS,
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
  };
}
