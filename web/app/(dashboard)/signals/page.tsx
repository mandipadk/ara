"use client";

import { useState, useMemo, useCallback } from "react";
import { Zap, Filter, X } from "lucide-react";
import { SignalFeed, SignalFeedSkeleton } from "@/components/signals/signal-feed";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useSignals } from "@/hooks/use-signals";
import type { ConfidenceLevel } from "@/lib/utils";

type SignalTypeFilter = "buy" | "sell" | null;
type ConfidenceFilter = ConfidenceLevel | null;

const SECTORS = [
  "Technology",
  "Financials",
  "Healthcare",
  "Consumer Discretionary",
  "Consumer Staples",
  "Energy",
  "Industrials",
  "Materials",
  "Utilities",
  "Real Estate",
];

export default function SignalsPage() {
  const [signalTypeFilter, setSignalTypeFilter] = useState<SignalTypeFilter>(null);
  const [confidenceFilter, setConfidenceFilter] = useState<ConfidenceFilter>(null);
  const [sectorFilter, setSectorFilter] = useState<string | null>(null);
  const [showFilters, setShowFilters] = useState(false);

  const { signals, isLoading } = useSignals({
    signalType: signalTypeFilter ?? undefined,
    confidenceLevel: confidenceFilter ?? undefined,
    sector: sectorFilter ?? undefined,
    limit: 100,
  });

  const activeFilterCount = useMemo(() => {
    let count = 0;
    if (signalTypeFilter) count++;
    if (confidenceFilter) count++;
    if (sectorFilter) count++;
    return count;
  }, [signalTypeFilter, confidenceFilter, sectorFilter]);

  const clearFilters = useCallback(() => {
    setSignalTypeFilter(null);
    setConfidenceFilter(null);
    setSectorFilter(null);
  }, []);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Signals</h1>
          <p className="text-sm text-muted-foreground">
            Live trading signal feed with real-time updates
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5">
            <div className="h-2 w-2 rounded-full bg-signal-buy animate-pulse-live" />
            <span className="text-xs text-muted-foreground">Live</span>
          </div>
          <Button
            variant={showFilters ? "secondary" : "outline"}
            size="sm"
            onClick={() => setShowFilters(!showFilters)}
          >
            <Filter className="mr-1.5 h-3.5 w-3.5" />
            Filters
            {activeFilterCount > 0 && (
              <Badge variant="default" className="ml-1.5 h-5 w-5 rounded-full p-0 text-xs">
                {activeFilterCount}
              </Badge>
            )}
          </Button>
        </div>
      </div>

      {/* Filters panel */}
      {showFilters && (
        <div className="animate-fade-in space-y-4 rounded-lg border border-border bg-card p-4">
          <div className="flex items-center justify-between">
            <span className="text-sm font-medium text-foreground">Filters</span>
            {activeFilterCount > 0 && (
              <Button variant="ghost" size="sm" onClick={clearFilters}>
                <X className="mr-1 h-3 w-3" />
                Clear all
              </Button>
            )}
          </div>

          {/* Signal Type */}
          <div className="space-y-2">
            <label className="text-xs font-medium text-muted-foreground">
              Signal Type
            </label>
            <div className="flex flex-wrap gap-2">
              {(["buy", "sell"] as const).map((type) => (
                <Button
                  key={type}
                  variant={signalTypeFilter === type ? "default" : "outline"}
                  size="sm"
                  onClick={() =>
                    setSignalTypeFilter(signalTypeFilter === type ? null : type)
                  }
                >
                  <Zap className="mr-1 h-3 w-3" />
                  {type.charAt(0).toUpperCase() + type.slice(1)}
                </Button>
              ))}
            </div>
          </div>

          {/* Confidence Level */}
          <div className="space-y-2">
            <label className="text-xs font-medium text-muted-foreground">
              Confidence Level
            </label>
            <div className="flex flex-wrap gap-2">
              {(["high", "medium", "low"] as const).map((level) => (
                <Button
                  key={level}
                  variant={confidenceFilter === level ? "default" : "outline"}
                  size="sm"
                  onClick={() =>
                    setConfidenceFilter(confidenceFilter === level ? null : level)
                  }
                >
                  {level.charAt(0).toUpperCase() + level.slice(1)}
                </Button>
              ))}
            </div>
          </div>

          {/* Sector */}
          <div className="space-y-2">
            <label className="text-xs font-medium text-muted-foreground">
              Sector
            </label>
            <div className="flex flex-wrap gap-2">
              {SECTORS.map((sector) => (
                <Button
                  key={sector}
                  variant={sectorFilter === sector ? "default" : "outline"}
                  size="sm"
                  onClick={() =>
                    setSectorFilter(sectorFilter === sector ? null : sector)
                  }
                  className="text-xs"
                >
                  {sector}
                </Button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Signal count */}
      <div className="text-sm text-muted-foreground">
        {signals.length} signal{signals.length !== 1 ? "s" : ""}
        {activeFilterCount > 0 && " (filtered)"}
      </div>

      {/* Signal feed */}
      {isLoading ? (
        <SignalFeedSkeleton count={10} />
      ) : (
        <SignalFeed
          signals={signals}
          emptyMessage="No signals match your filters"
        />
      )}
    </div>
  );
}
