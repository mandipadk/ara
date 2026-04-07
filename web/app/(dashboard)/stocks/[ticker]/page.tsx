"use client";

import { useMemo } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  TrendingUp,
  TrendingDown,
  Minus,
  ExternalLink,
  FileText,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PriceChart, PriceChartSkeleton } from "@/components/charts/price-chart";
import { ScoreBreakdown } from "@/components/stocks/score-breakdown";
import { SignalFeed, SignalFeedSkeleton } from "@/components/signals/signal-feed";
import { useStockDetail, useStockBars } from "@/hooks/use-stocks";
import { useSignals } from "@/hooks/use-signals";
import { useSentimentSummary } from "@/hooks/use-sentiment";
import {
  formatCurrency,
  formatPercent,
  getConfidenceLevel,
  cn,
} from "@/lib/utils";

export default function StockDetailPage() {
  const params = useParams();
  const ticker = (params.ticker as string).toUpperCase();

  const { stock } = useStockDetail(ticker);
  const { bars, isLoading: barsLoading } = useStockBars(ticker);
  const { signals, isLoading: signalsLoading } = useSignals();
  const { sentiment, isLoading: sentimentLoading, error: sentimentError } = useSentimentSummary(ticker);

  const stockSignals = useMemo(
    () => signals.filter((s) => s.ticker === ticker),
    [signals, ticker]
  );

  if (!stock) {
    return (
      <div className="space-y-6">
        <Link href="/stocks">
          <Button variant="ghost" size="sm">
            <ArrowLeft className="mr-1.5 h-4 w-4" />
            Back to Stocks
          </Button>
        </Link>
        <div className="flex h-64 items-center justify-center">
          <div className="text-center">
            <p className="text-lg font-semibold text-foreground">{ticker}</p>
            <p className="text-sm text-muted-foreground">
              Loading stock data...
            </p>
          </div>
        </div>
      </div>
    );
  }

  const signalVariant =
    stock.signal === "buy"
      ? "buy"
      : stock.signal === "sell"
        ? "sell"
        : "hold";

  const SignalIcon =
    stock.signal === "buy"
      ? TrendingUp
      : stock.signal === "sell"
        ? TrendingDown
        : Minus;

  const confLevel = getConfidenceLevel(stock.confidence);
  const confVariant =
    confLevel === "high"
      ? "buy"
      : confLevel === "medium"
        ? "caution"
        : "secondary";

  return (
    <div className="space-y-6">
      {/* Back button */}
      <Link href="/stocks">
        <Button variant="ghost" size="sm">
          <ArrowLeft className="mr-1.5 h-4 w-4" />
          Back to Stocks
        </Button>
      </Link>

      {/* Stock header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="font-mono text-3xl font-bold text-foreground">
              {stock.ticker}
            </h1>
            <Badge variant={signalVariant} className="flex items-center gap-1">
              <SignalIcon className="h-3.5 w-3.5" />
              {stock.signal.toUpperCase()}
            </Badge>
            <Badge variant={confVariant}>
              {(stock.confidence * 100).toFixed(0)}% conf
            </Badge>
          </div>
          <p className="text-sm text-muted-foreground">
            {stock.sector}
          </p>
        </div>

        <div className="text-right">
          <div className="tabular-nums text-3xl font-bold text-foreground">
            {formatCurrency(stock.price ?? 0)}
          </div>
          <div
            className={cn(
              "tabular-nums text-sm font-medium",
              (stock.change_pct ?? 0) > 0
                ? "text-signal-buy"
                : (stock.change_pct ?? 0) < 0
                  ? "text-signal-sell"
                  : "text-muted-foreground"
            )}
          >
            {formatPercent(stock.change_pct ?? 0)} today
          </div>
        </div>
      </div>

      {/* Composite Score */}
      <Card>
        <CardContent className="flex items-center justify-between p-4">
          <div>
            <p className="text-xs font-medium text-muted-foreground">
              Composite Score
            </p>
            <p
              className={cn(
                "tabular-nums text-2xl font-bold",
                stock.composite_score > 0.3
                  ? "text-signal-buy"
                  : stock.composite_score < -0.3
                    ? "text-signal-sell"
                    : "text-muted-foreground"
              )}
            >
              {stock.composite_score > 0 ? "+" : ""}
              {stock.composite_score.toFixed(3)}
            </p>
          </div>
          <div className="flex gap-2">
            <Button variant="outline" size="sm" asChild>
              <a
                href={`https://finance.yahoo.com/quote/${stock.ticker}`}
                target="_blank"
                rel="noopener noreferrer"
              >
                Yahoo Finance
                <ExternalLink className="ml-1 h-3 w-3" />
              </a>
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Price Chart */}
      <Card>
        <CardHeader className="p-4 pb-2">
          <CardTitle className="text-sm font-semibold text-foreground">
            Price Chart (90 Days)
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-2">
          {barsLoading ? (
            <PriceChartSkeleton height={400} />
          ) : (
            <PriceChart bars={bars} height={400} showVolume />
          )}
        </CardContent>
      </Card>

      {/* Score Breakdown */}
      <div>
        <h2 className="mb-3 text-sm font-semibold text-foreground">
          Factor Score Breakdown
        </h2>
        <ScoreBreakdown
          trendZ={stock.trend_z}
          momentumZ={stock.momentum_z}
          volumeZ={stock.volume_z}
          volatilityZ={stock.volatility_z}
          contractZ={stock.contract_z}
          mlZ={stock.ml_z}
        />
      </div>

      {/* Sentiment */}
      <Card>
        <CardHeader className="p-4">
          <CardTitle className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
            <FileText className="h-4 w-4" />
            Sentiment
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          {sentimentLoading ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Loading sentiment data...
            </p>
          ) : sentimentError ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              Sentiment data unavailable
            </p>
          ) : sentiment ? (
            <div className="space-y-4">
              {/* Z-score and filing count */}
              <div className="flex items-center gap-3">
                <div
                  className={cn(
                    "tabular-nums text-lg font-bold",
                    sentiment.sentiment_z > 0.5
                      ? "text-signal-buy"
                      : sentiment.sentiment_z < -0.5
                        ? "text-signal-sell"
                        : "text-muted-foreground"
                  )}
                >
                  Sentiment Z: {sentiment.sentiment_z > 0 ? "+" : ""}
                  {sentiment.sentiment_z.toFixed(2)}
                </div>
                <Badge
                  variant={
                    sentiment.sentiment_z > 0.5
                      ? "buy"
                      : sentiment.sentiment_z < -0.5
                        ? "sell"
                        : "secondary"
                  }
                >
                  {sentiment.sentiment_z > 0.5
                    ? "Positive"
                    : sentiment.sentiment_z < -0.5
                      ? "Negative"
                      : "Neutral"}
                </Badge>
              </div>
              <p className="text-xs text-muted-foreground">
                Based on {sentiment.filing_count} recent SEC filing
                {sentiment.filing_count !== 1 ? "s" : ""} analyzed
              </p>

              {/* Filing list */}
              {sentiment.filings.length > 0 ? (
                <div className="space-y-2">
                  {sentiment.filings.map((filing, idx) => (
                    <div
                      key={idx}
                      className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium text-foreground">
                          {filing.title}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {new Date(filing.date).toLocaleDateString()}
                        </p>
                      </div>
                      <div
                        className={cn(
                          "ml-3 shrink-0 tabular-nums text-sm font-semibold",
                          filing.sentiment_score > 0
                            ? "text-signal-buy"
                            : filing.sentiment_score < 0
                              ? "text-signal-sell"
                              : "text-muted-foreground"
                        )}
                      >
                        {filing.sentiment_score > 0 ? "+" : ""}
                        {filing.sentiment_score.toFixed(2)}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="py-4 text-center text-sm text-muted-foreground">
                  No recent filings
                </p>
              )}
            </div>
          ) : (
            <p className="py-4 text-center text-sm text-muted-foreground">
              No recent filings
            </p>
          )}
        </CardContent>
      </Card>

      {/* Signal History */}
      <Card>
        <CardHeader className="p-4">
          <CardTitle className="text-sm font-semibold text-foreground">
            Signal History for {stock.ticker}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          {signalsLoading ? (
            <SignalFeedSkeleton count={5} />
          ) : stockSignals.length > 0 ? (
            <SignalFeed signals={stockSignals} compact />
          ) : (
            <p className="py-8 text-center text-sm text-muted-foreground">
              No signal history for {stock.ticker}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Government Contracts (if applicable) */}
      {stock.contract_z !== 0 && (
        <Card>
          <CardHeader className="p-4">
            <CardTitle className="text-sm font-semibold text-foreground">
              Government Contract Activity
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="flex items-center gap-3">
              <div
                className={cn(
                  "tabular-nums text-lg font-bold",
                  stock.contract_z > 1
                    ? "text-signal-buy"
                    : stock.contract_z < -1
                      ? "text-signal-sell"
                      : "text-muted-foreground"
                )}
              >
                Contract Z: {stock.contract_z > 0 ? "+" : ""}
                {stock.contract_z.toFixed(2)}
              </div>
              <Badge variant={stock.contract_z > 0.5 ? "buy" : stock.contract_z < -0.5 ? "sell" : "secondary"}>
                {stock.contract_z > 0.5
                  ? "Above Average"
                  : stock.contract_z < -0.5
                    ? "Below Average"
                    : "Neutral"}
              </Badge>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Government contract activity relative to historical norms. Positive values indicate increased contract wins or renewals.
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
