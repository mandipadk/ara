"use client";

import { useMemo } from "react";
import { SignalCard } from "@/components/signals/signal-card";
import type { Signal } from "@/lib/supabase";

interface SignalFeedProps {
  signals: Signal[];
  compact?: boolean;
  maxItems?: number;
  emptyMessage?: string;
}

export function SignalFeed({
  signals,
  compact = false,
  maxItems,
  emptyMessage = "No signals yet",
}: SignalFeedProps) {
  const displaySignals = useMemo(() => {
    if (maxItems) return signals.slice(0, maxItems);
    return signals;
  }, [signals, maxItems]);

  if (displaySignals.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-muted-foreground">
        <p className="text-sm">{emptyMessage}</p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {displaySignals.map((signal) => (
        <div key={signal.id} className="animate-fade-in">
          <SignalCard signal={signal} compact={compact} />
        </div>
      ))}
    </div>
  );
}

/** Skeleton loader for signal feed */
export function SignalFeedSkeleton({ count = 5 }: { count?: number }) {
  return (
    <div className="space-y-2">
      {Array.from({ length: count }).map((_, i) => (
        <div
          key={i}
          className="skeleton h-[72px] w-full rounded-lg"
          aria-hidden="true"
        />
      ))}
    </div>
  );
}
