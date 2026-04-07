"use client";

import { useMemo } from "react";
import {
  TrendingUp,
  Gauge,
  BarChart3,
  Activity,
  FileText,
  Brain,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn, formatNumber } from "@/lib/utils";

interface ScoreItem {
  label: string;
  value: number;
  icon: React.ElementType;
}

interface ScoreBreakdownProps {
  trendZ: number;
  momentumZ: number;
  volumeZ: number;
  volatilityZ: number;
  contractZ: number;
  mlZ: number;
}

export function ScoreBreakdown({
  trendZ,
  momentumZ,
  volumeZ,
  volatilityZ,
  contractZ,
  mlZ,
}: ScoreBreakdownProps) {
  const scores = useMemo<ScoreItem[]>(
    () => [
      { label: "Trend", value: trendZ, icon: TrendingUp },
      { label: "Momentum", value: momentumZ, icon: Gauge },
      { label: "Volume", value: volumeZ, icon: BarChart3 },
      { label: "Volatility", value: volatilityZ, icon: Activity },
      { label: "Contracts", value: contractZ, icon: FileText },
      { label: "ML Model", value: mlZ, icon: Brain },
    ],
    [trendZ, momentumZ, volumeZ, volatilityZ, contractZ, mlZ]
  );

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
      {scores.map((score) => {
        const Icon = score.icon;
        const barWidth = Math.min(Math.abs(score.value) / 3, 1) * 100;
        const isPositive = score.value >= 0;

        return (
          <Card key={score.label} className="overflow-hidden">
            <CardHeader className="p-3 pb-1">
              <CardTitle className="flex items-center gap-1.5 text-xs">
                <Icon className="h-3.5 w-3.5" />
                {score.label}
              </CardTitle>
            </CardHeader>
            <CardContent className="p-3 pt-1">
              <div
                className={cn(
                  "tabular-nums text-xl font-bold",
                  score.value > 1
                    ? "text-signal-buy"
                    : score.value < -1
                      ? "text-signal-sell"
                      : "text-muted-foreground"
                )}
              >
                {score.value > 0 ? "+" : ""}
                {formatNumber(score.value)}
              </div>

              {/* Z-score bar visualization */}
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className={cn(
                    "h-full rounded-full transition-all duration-500",
                    isPositive ? "bg-signal-buy" : "bg-signal-sell"
                  )}
                  style={{
                    width: `${barWidth}%`,
                    marginLeft: isPositive ? "50%" : `${50 - barWidth}%`,
                  }}
                />
              </div>
              <div className="mt-1 flex justify-between text-[10px] text-muted-foreground">
                <span>-3</span>
                <span>0</span>
                <span>+3</span>
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
