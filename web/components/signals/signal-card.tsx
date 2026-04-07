"use client";

import Link from "next/link";
import { ArrowUpRight, ArrowDownRight, Minus, Clock } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import type { Signal } from "@/lib/supabase";
import {
  formatCurrency,
  formatRelativeTime,
  getConfidenceLevel,
  cn,
} from "@/lib/utils";

interface SignalCardProps {
  signal: Signal;
  compact?: boolean;
}

export function SignalCard({ signal, compact = false }: SignalCardProps) {
  const confidenceLevel = getConfidenceLevel(signal.confidence);

  const signalIcon =
    signal.signal === "buy" ? (
      <ArrowUpRight className="h-4 w-4" />
    ) : signal.signal === "sell" ? (
      <ArrowDownRight className="h-4 w-4" />
    ) : (
      <Minus className="h-4 w-4" />
    );

  const signalVariant =
    signal.signal === "buy"
      ? "buy"
      : signal.signal === "sell"
        ? "sell"
        : "hold";

  const topFactors = Object.entries(signal.factors)
    .sort(([, a], [, b]) => Math.abs(b as number) - Math.abs(a as number))
    .slice(0, 3);

  if (compact) {
    return (
      <Link href={`/stocks/${signal.ticker}`}>
        <div className="flex items-center justify-between rounded-md border border-border px-3 py-2 transition-colors hover:bg-accent/50">
          <div className="flex items-center gap-3">
            <Badge variant={signalVariant} className="flex items-center gap-1">
              {signalIcon}
              {signal.signal.toUpperCase()}
            </Badge>
            <span className="font-mono text-sm font-semibold text-foreground">
              {signal.ticker}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <span className="tabular-nums text-sm text-foreground">
              {formatCurrency(signal.price ?? 0)}
            </span>
            <span className="tabular-nums text-xs text-muted-foreground">
              {(signal.confidence * 100).toFixed(0)}%
            </span>
          </div>
        </div>
      </Link>
    );
  }

  return (
    <Link href={`/stocks/${signal.ticker}`}>
      <Card className="transition-colors hover:border-primary/30 hover:bg-accent/30">
        <CardContent className="p-4">
          <div className="flex items-start justify-between">
            {/* Left: Ticker + Signal */}
            <div className="flex items-center gap-3">
              <Badge variant={signalVariant} className="flex items-center gap-1">
                {signalIcon}
                {signal.signal.toUpperCase()}
              </Badge>
              <div>
                <span className="font-mono text-base font-semibold text-foreground">
                  {signal.ticker}
                </span>
                <span className="ml-2 text-xs text-muted-foreground">
                  {signal.sector}
                </span>
              </div>
            </div>

            {/* Right: Price + Score */}
            <div className="text-right">
              <div className="tabular-nums text-sm font-medium text-foreground">
                {formatCurrency(signal.price ?? 0)}
              </div>
              <div
                className={cn(
                  "tabular-nums text-xs font-medium",
                  signal.composite_score > 0 ? "text-signal-buy" : "text-signal-sell"
                )}
              >
                Score: {signal.composite_score > 0 ? "+" : ""}
                {signal.composite_score.toFixed(2)}
              </div>
            </div>
          </div>

          {/* Bottom: Confidence + Factors + Time */}
          <div className="mt-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Badge
                variant={
                  confidenceLevel === "high"
                    ? "buy"
                    : confidenceLevel === "medium"
                      ? "caution"
                      : "secondary"
                }
              >
                {(signal.confidence * 100).toFixed(0)}% confidence
              </Badge>
              <div className="flex gap-1">
                {topFactors.map(([key, value]) => (
                  <span
                    key={key}
                    className={cn(
                      "text-xs",
                      (value as number) > 0 ? "text-signal-buy" : "text-signal-sell"
                    )}
                  >
                    {key}
                  </span>
                ))}
              </div>
            </div>
            <div className="flex items-center gap-1 text-xs text-muted-foreground">
              <Clock className="h-3 w-3" />
              {formatRelativeTime(signal.created_at)}
            </div>
          </div>
        </CardContent>
      </Card>
    </Link>
  );
}
