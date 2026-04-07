"use client";

import { useQuery } from "@tanstack/react-query";
import {
  api,
  type SentimentSummaryResponse,
  type TickerSentiment,
} from "@/lib/api";

export function useSentimentSummary(ticker: string) {
  const query = useQuery<SentimentSummaryResponse>({
    queryKey: ["sentiment-summary"],
    queryFn: async () => {
      return await api.getSentimentSummary();
    },
    staleTime: 10 * 60 * 1000, // 10 minutes
    retry: false,
  });

  const tickerSentiment: TickerSentiment | null =
    query.data?.tickers.find((t) => t.ticker === ticker) ?? null;

  return {
    sentiment: tickerSentiment,
    isLoading: query.isLoading,
    error: query.error,
  };
}
