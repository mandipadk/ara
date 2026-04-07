"use client";

import { useMemo } from "react";
import {
  Zap,
  Clock,
  Database,
  Brain,
  TrendingUp,
  TrendingDown,
  Activity,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { SignalFeed, SignalFeedSkeleton } from "@/components/signals/signal-feed";
import { useBotStatus } from "@/hooks/use-bot-status";
import { useSignals } from "@/hooks/use-signals";
import { cn, formatRelativeTime, getConfidenceLevel } from "@/lib/utils";

export default function OverviewPage() {
  const { botStatus, isActive } = useBotStatus();
  const { signals, buySignals, sellSignals, isLoading } = useSignals();

  const regime = botStatus?.market_regime ?? "unknown";
  const regimeVariant = (
    regime === "bull" ? "bull" : regime === "bear" ? "bear" : regime === "sideways" ? "sideways" : "secondary"
  ) as "bull" | "bear" | "sideways" | "secondary";

  const recentSignals = useMemo(
    () => signals.slice(0, 10),
    [signals]
  );

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Overview</h1>
        <p className="text-sm text-muted-foreground">
          Real-time trading signal dashboard
        </p>
      </div>

      {/* Top stats row */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {/* Bot Status Card */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-xs">
              <Activity className="h-3.5 w-3.5" />
              Bot Status
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="flex items-center gap-2">
              <div
                className={cn(
                  "h-2.5 w-2.5 rounded-full",
                  isActive
                    ? "bg-signal-buy animate-pulse-live"
                    : "bg-signal-hold"
                )}
              />
              <span className="text-lg font-bold text-foreground">
                {isActive ? "Active" : "Offline"}
              </span>
            </div>
            {botStatus?.last_poll_at && (
              <p className="mt-1 text-xs text-muted-foreground">
                Last poll {formatRelativeTime(botStatus.last_poll_at)}
              </p>
            )}
          </CardContent>
        </Card>

        {/* Market Regime */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-xs">
              <TrendingUp className="h-3.5 w-3.5" />
              Market Regime
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <Badge variant={regimeVariant} className="text-sm font-semibold">
              {regime.charAt(0).toUpperCase() + regime.slice(1)}
            </Badge>
          </CardContent>
        </Card>

        {/* Signals Today */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-xs">
              <Zap className="h-3.5 w-3.5" />
              Signals Today
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <span className="tabular-nums text-2xl font-bold text-foreground">
              {botStatus?.signals_today ?? signals.length}
            </span>
          </CardContent>
        </Card>

        {/* Quick Info */}
        <Card>
          <CardHeader className="p-4 pb-2">
            <CardTitle className="flex items-center gap-1.5 text-xs">
              <Brain className="h-3.5 w-3.5" />
              Model
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <span className="font-mono text-sm font-semibold text-foreground">
              {botStatus?.model_version ?? "v2.1.0"}
            </span>
            <div className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
              <Database className="h-3 w-3" />
              {botStatus?.data_source ?? "polygon"}
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Main content grid */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Left column: Signal tables */}
        <div className="space-y-6 lg:col-span-2">
          {/* Top Buy Signals */}
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <TrendingUp className="h-4 w-4 text-signal-buy" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Top Buy Signals
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 pt-0">
              {isLoading ? (
                <SignalFeedSkeleton count={5} />
              ) : (
                <SignalTable signals={buySignals} type="buy" />
              )}
            </CardContent>
          </Card>

          {/* Top Sell Signals */}
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <TrendingDown className="h-4 w-4 text-signal-sell" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Top Sell Signals
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 pt-0">
              {isLoading ? (
                <SignalFeedSkeleton count={5} />
              ) : (
                <SignalTable signals={sellSignals} type="sell" />
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right column: Recent signal feed */}
        <div>
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <Clock className="h-4 w-4 text-muted-foreground" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Recent Signals
              </CardTitle>
              <div className="ml-auto flex items-center gap-1.5">
                <div className="h-2 w-2 rounded-full bg-signal-buy animate-pulse-live" />
                <span className="text-xs text-muted-foreground">Live</span>
              </div>
            </CardHeader>
            <CardContent className="max-h-[600px] overflow-y-auto p-4 pt-0 scrollbar-thin">
              {isLoading ? (
                <SignalFeedSkeleton count={8} />
              ) : (
                <SignalFeed signals={recentSignals} compact />
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

// ----- Helper sub-component for buy/sell signal tables -----

import Link from "next/link";
import type { Signal } from "@/lib/supabase";
import { formatCurrency } from "@/lib/utils";

function SignalTable({
  signals,
  type,
}: {
  signals: Signal[];
  type: "buy" | "sell";
}) {
  if (signals.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-muted-foreground">
        No {type} signals at the moment
      </p>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full" role="grid">
        <thead>
          <tr className="border-b border-border text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            <th className="pb-2 pr-3">Ticker</th>
            <th className="pb-2 pr-3">Price</th>
            <th className="pb-2 pr-3">Score</th>
            <th className="pb-2 pr-3">Confidence</th>
            <th className="pb-2">Sector</th>
          </tr>
        </thead>
        <tbody>
          {signals.map((signal) => {
            const confLevel = getConfidenceLevel(signal.confidence);
            const confVariant =
              confLevel === "high"
                ? "buy"
                : confLevel === "medium"
                  ? "caution"
                  : "secondary";
            return (
              <tr
                key={signal.id}
                className="border-b border-border/30 transition-colors hover:bg-accent/30"
              >
                <td className="py-2.5 pr-3">
                  <Link
                    href={`/stocks/${signal.ticker}`}
                    className="font-mono text-sm font-semibold text-foreground hover:text-primary"
                  >
                    {signal.ticker}
                  </Link>
                </td>
                <td className="tabular-nums py-2.5 pr-3 text-sm text-foreground">
                  {formatCurrency(signal.price ?? 0)}
                </td>
                <td className="py-2.5 pr-3">
                  <span
                    className={cn(
                      "tabular-nums text-sm font-semibold",
                      type === "buy" ? "text-signal-buy" : "text-signal-sell"
                    )}
                  >
                    {signal.composite_score > 0 ? "+" : ""}
                    {signal.composite_score.toFixed(2)}
                  </span>
                </td>
                <td className="py-2.5 pr-3">
                  <Badge variant={confVariant} className="text-xs">
                    {(signal.confidence * 100).toFixed(0)}%
                  </Badge>
                </td>
                <td className="py-2.5 text-xs text-muted-foreground">
                  {signal.sector}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
