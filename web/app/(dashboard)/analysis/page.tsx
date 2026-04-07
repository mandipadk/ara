"use client";

import { useMemo } from "react";
import {
  TrendingUp,
  TrendingDown,
  BarChart3,
  Target,
  Activity,
  ArrowUpRight,
  ArrowDownRight,
  Minus,
  Shield,
  Grid3X3,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  useRegimeHistory,
  useFactorPerformance,
  useScoreDistribution,
  useTopMovers,
  useCorrelationMatrix,
  useSignalAccuracy,
} from "@/hooks/use-analysis";
import { useBotStatus } from "@/hooks/use-bot-status";

// ── Helpers ─────────────────────────────────────────────────────────────────

const REGIME_CONFIG = {
  bull: {
    label: "Bullish",
    color: "bg-regime-bull/15 text-regime-bull border-regime-bull/25",
    dotColor: "bg-regime-bull",
    description: "Trend-following signals weighted heavily. Low volatility detected.",
  },
  bear: {
    label: "Bearish",
    color: "bg-regime-bear/15 text-regime-bear border-regime-bear/25",
    dotColor: "bg-regime-bear",
    description: "Momentum reversals and volatility signals amplified.",
  },
  sideways: {
    label: "Sideways",
    color: "bg-regime-sideways/15 text-regime-sideways border-regime-sideways/25",
    dotColor: "bg-regime-sideways",
    description: "Range-bound market. All factor categories weighted equally.",
  },
} as const;

const REGIME_TIMELINE_COLORS = {
  bull: "bg-regime-bull",
  bear: "bg-regime-bear",
  sideways: "bg-regime-sideways",
} as const;

const FACTORS = ["trend", "momentum", "volume", "volatility", "contract", "ml"] as const;

function formatPct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

function formatScore(value: number): string {
  return value >= 0 ? `+${value.toFixed(2)}` : value.toFixed(2);
}

function correlationColor(value: number): string {
  if (value === 0) return "bg-muted/50 text-muted-foreground";
  if (value >= 0.6) return "bg-emerald-500/25 text-emerald-400";
  if (value >= 0.3) return "bg-emerald-500/10 text-emerald-400/70";
  if (value > 0) return "bg-emerald-500/5 text-muted-foreground";
  if (value <= -0.3) return "bg-red-500/20 text-red-400";
  if (value < 0) return "bg-red-500/5 text-red-400/60";
  return "bg-muted/50 text-muted-foreground";
}

function barColor(value: number): string {
  if (value >= 0.35) return "bg-emerald-500";
  if (value >= 0.2) return "bg-emerald-500/70";
  if (value > 0) return "bg-emerald-500/40";
  return "bg-muted";
}

// ── Page Component ──────────────────────────────────────────────────────────

export default function AnalysisPage() {
  const { botStatus } = useBotStatus();
  const { regimeHistory } = useRegimeHistory();
  const { factorPerformance } = useFactorPerformance();
  const { distribution } = useScoreDistribution();
  const { topMovers } = useTopMovers();
  const { correlations } = useCorrelationMatrix();
  const { accuracy } = useSignalAccuracy();

  const currentRegime = (botStatus?.market_regime ?? "bull") as keyof typeof REGIME_CONFIG;
  const regimeConf = REGIME_CONFIG[currentRegime] ?? REGIME_CONFIG.bull;

  // Derive current confidence from latest regime entry
  const currentConfidence = useMemo(() => {
    if (!regimeHistory.length) return 0;
    return regimeHistory[regimeHistory.length - 1].confidence;
  }, [regimeHistory]);

  // Split movers into up and down
  const { moversUp, moversDown } = useMemo(() => {
    const sorted = [...topMovers].sort((a, b) => b.delta - a.delta);
    return {
      moversUp: sorted.filter((m) => m.delta > 0).slice(0, 5),
      moversDown: sorted.filter((m) => m.delta < 0).slice(-5).reverse(),
    };
  }, [topMovers]);

  // Compute total timeline days for width calculations
  const timelineTotalDays = useMemo(() => {
    if (!regimeHistory.length) return 30;
    const first = new Date(regimeHistory[0].startDate).getTime();
    const last = new Date(regimeHistory[regimeHistory.length - 1].endDate).getTime();
    return Math.max(1, Math.round((last - first) / (1000 * 60 * 60 * 24)));
  }, [regimeHistory]);

  // Max factor contribution for bar scaling
  const maxContribution = useMemo(() => {
    return Math.max(...factorPerformance.map((f) => f.avgContribution), 0.01);
  }, [factorPerformance]);

  // Max distribution count for histogram scaling
  const maxDistCount = useMemo(() => {
    return Math.max(...distribution.map((d) => d.count), 1);
  }, [distribution]);

  // Build correlation lookup
  const correlationLookup = useMemo(() => {
    const map = new Map<string, number>();
    for (const entry of correlations) {
      map.set(`${entry.row}:${entry.col}`, entry.value);
    }
    return map;
  }, [correlations]);

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">Analysis</h1>
        <p className="text-sm text-muted-foreground">
          Model performance, regime history, and factor attribution
        </p>
      </div>

      {/* ── Top Row: 3 summary cards ────────────────────────────────────── */}
      <div className="grid gap-4 md:grid-cols-3">
        {/* Current Regime */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <Activity className="h-4 w-4" />
              Current Regime
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex items-center gap-3">
              <div
                className={`flex items-center gap-2 rounded-lg border px-4 py-2.5 text-lg font-bold ${regimeConf.color}`}
              >
                <div className={`h-2.5 w-2.5 rounded-full ${regimeConf.dotColor}`} />
                {regimeConf.label}
              </div>
              <div className="text-right">
                <div className="text-2xl font-bold text-foreground tabular-nums">
                  {formatPct(currentConfidence)}
                </div>
                <div className="text-xs text-muted-foreground">confidence</div>
              </div>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-muted-foreground">
              {regimeConf.description}
            </p>
          </CardContent>
        </Card>

        {/* Factor Performance */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4" />
              Factor Performance
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-2">
              {factorPerformance
                .filter((f) => f.signalCount > 0)
                .sort((a, b) => b.avgContribution - a.avgContribution)
                .map((f) => (
                  <div key={f.factor} className="flex items-center gap-2">
                    <span className="w-16 text-xs font-medium text-muted-foreground capitalize">
                      {f.factor}
                    </span>
                    <div className="flex-1">
                      <div className="h-4 w-full rounded-sm bg-muted/30">
                        <div
                          className={`h-full rounded-sm transition-all ${barColor(f.avgContribution)}`}
                          style={{
                            width: `${Math.round((f.avgContribution / maxContribution) * 100)}%`,
                          }}
                        />
                      </div>
                    </div>
                    <span className="w-8 text-right text-xs tabular-nums text-foreground">
                      {f.avgContribution.toFixed(2)}
                    </span>
                  </div>
                ))}
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Average z-score contribution per factor category
            </p>
          </CardContent>
        </Card>

        {/* Signal Accuracy */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2">
              <Target className="h-4 w-4" />
              Signal Accuracy
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="flex items-baseline gap-1">
              <span className="text-4xl font-bold tabular-nums text-foreground">
                {formatPct(accuracy.winRate)}
              </span>
              <span className="text-sm text-muted-foreground">win rate</span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              {accuracy.profitableSignals} of {accuracy.totalSignals} buy signals
              were profitable
            </p>
            <div className="mt-4 flex gap-4">
              <div>
                <div className="text-lg font-semibold tabular-nums text-foreground">
                  {accuracy.totalSignals}
                </div>
                <div className="text-xs text-muted-foreground">total signals</div>
              </div>
              <div>
                <div className="text-lg font-semibold tabular-nums text-signal-buy">
                  {accuracy.profitableSignals}
                </div>
                <div className="text-xs text-muted-foreground">profitable</div>
              </div>
              <div>
                <div className="text-lg font-semibold tabular-nums text-signal-sell">
                  {accuracy.totalSignals - accuracy.profitableSignals}
                </div>
                <div className="text-xs text-muted-foreground">unprofitable</div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* ── Main Content: Two columns ───────────────────────────────────── */}
      <div className="grid gap-4 lg:grid-cols-2">
        {/* ── Left Column ─────────────────────────────────────────────── */}
        <div className="space-y-4">
          {/* Regime History Timeline */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <Activity className="h-4 w-4" />
                Regime History
                <span className="ml-auto text-xs font-normal text-muted-foreground">
                  Last 30 days
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {/* Timeline bar */}
              <div className="flex h-10 w-full overflow-hidden rounded-lg border border-border">
                {regimeHistory.map((entry, i) => {
                  const startMs = new Date(entry.startDate).getTime();
                  const endMs = new Date(entry.endDate).getTime();
                  const days = Math.max(
                    1,
                    Math.round((endMs - startMs) / (1000 * 60 * 60 * 24))
                  );
                  const widthPct = (days / timelineTotalDays) * 100;
                  const color =
                    REGIME_TIMELINE_COLORS[
                      entry.regime as keyof typeof REGIME_TIMELINE_COLORS
                    ] ?? "bg-muted";

                  return (
                    <div
                      key={i}
                      className={`${color} flex items-center justify-center transition-all hover:opacity-80`}
                      style={{ width: `${widthPct}%` }}
                      title={`${entry.regime} — ${entry.startDate} to ${entry.endDate} (${formatPct(entry.confidence)} conf.)`}
                    >
                      <span className="text-[10px] font-semibold uppercase text-white/80 drop-shadow-sm">
                        {widthPct > 15 ? entry.regime : ""}
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Date labels */}
              <div className="mt-2 flex justify-between text-[10px] text-muted-foreground">
                {regimeHistory.length > 0 && (
                  <>
                    <span>{regimeHistory[0].startDate}</span>
                    <span>
                      {regimeHistory[regimeHistory.length - 1].endDate}
                    </span>
                  </>
                )}
              </div>

              {/* Transition list */}
              <div className="mt-4 space-y-2">
                {regimeHistory.map((entry, i) => {
                  const startMs = new Date(entry.startDate).getTime();
                  const endMs = new Date(entry.endDate).getTime();
                  const days = Math.round(
                    (endMs - startMs) / (1000 * 60 * 60 * 24)
                  );
                  return (
                    <div
                      key={i}
                      className="flex items-center justify-between rounded-md bg-muted/30 px-3 py-2"
                    >
                      <div className="flex items-center gap-2">
                        <Badge
                          variant={
                            entry.regime as "bull" | "bear" | "sideways"
                          }
                        >
                          {entry.regime}
                        </Badge>
                        <span className="text-xs text-muted-foreground">
                          {entry.startDate} — {entry.endDate}
                        </span>
                      </div>
                      <div className="flex items-center gap-3">
                        <span className="text-xs tabular-nums text-foreground">
                          {formatPct(entry.confidence)}
                        </span>
                        <span className="text-xs text-muted-foreground">
                          {days}d
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>

          {/* Factor Correlation Matrix */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <Grid3X3 className="h-4 w-4" />
                Factor Correlation Matrix
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr>
                      <th className="p-1 text-left text-[10px] font-medium text-muted-foreground" />
                      {FACTORS.map((f) => (
                        <th
                          key={f}
                          className="p-1 text-center text-[10px] font-medium uppercase text-muted-foreground"
                        >
                          {f.slice(0, 4)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {FACTORS.map((row) => (
                      <tr key={row}>
                        <td className="p-1 text-right text-[10px] font-medium uppercase text-muted-foreground pr-2">
                          {row.slice(0, 4)}
                        </td>
                        {FACTORS.map((col) => {
                          const val =
                            correlationLookup.get(`${row}:${col}`) ?? 0;
                          return (
                            <td key={col} className="p-0.5">
                              <div
                                className={`flex h-9 w-full items-center justify-center rounded text-[11px] font-medium tabular-nums ${correlationColor(val)}`}
                              >
                                {val.toFixed(2)}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-[10px] text-muted-foreground">
                Cross-sectional correlation between factor z-scores. Green = positive, Red = negative.
              </p>
            </CardContent>
          </Card>
        </div>

        {/* ── Right Column ────────────────────────────────────────────── */}
        <div className="space-y-4">
          {/* Score Distribution */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4" />
                Score Distribution
                <span className="ml-auto text-xs font-normal text-muted-foreground">
                  {distribution.reduce((s, d) => s + d.count, 0)} stocks
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-2">
                {distribution.map((bin) => {
                  const isNegative =
                    bin.bin.includes("-") && !bin.bin.startsWith("0");
                  const fillColor = isNegative
                    ? "bg-red-500/70"
                    : "bg-emerald-500/70";
                  const widthPct = Math.round(
                    (bin.count / maxDistCount) * 100
                  );

                  return (
                    <div key={bin.bin} className="flex items-center gap-3">
                      <span className="w-16 text-right text-xs tabular-nums text-muted-foreground">
                        {bin.bin}
                      </span>
                      <div className="flex-1">
                        <div className="h-7 w-full rounded bg-muted/20">
                          <div
                            className={`flex h-full items-center rounded transition-all ${fillColor}`}
                            style={{ width: `${widthPct}%` }}
                          >
                            <span className="px-2 text-[11px] font-medium text-white/90">
                              {bin.count}
                            </span>
                          </div>
                        </div>
                      </div>
                      <span className="w-20 text-xs text-muted-foreground">
                        {bin.label}
                      </span>
                    </div>
                  );
                })}
              </div>
              <p className="mt-3 text-xs text-muted-foreground">
                Distribution of composite scores across the stock universe
              </p>
            </CardContent>
          </Card>

          {/* Top Movers */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2">
                <Shield className="h-4 w-4" />
                Top Movers
                <span className="ml-auto text-xs font-normal text-muted-foreground">
                  Since last cycle
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent>
              {/* Gainers */}
              <div className="mb-4">
                <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-signal-buy">
                  <TrendingUp className="h-3.5 w-3.5" />
                  Biggest Score Increases
                </div>
                <div className="space-y-1">
                  {moversUp.map((m) => (
                    <div
                      key={m.ticker}
                      className="flex items-center justify-between rounded-md bg-signal-buy/5 px-3 py-2"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-foreground">
                          {m.ticker}
                        </span>
                        <span className="text-xs tabular-nums text-muted-foreground">
                          {formatScore(m.previousScore)}
                        </span>
                        <Minus className="h-3 w-3 text-muted-foreground/50" />
                        <span className="text-xs tabular-nums text-foreground font-medium">
                          {formatScore(m.currentScore)}
                        </span>
                      </div>
                      <div className="flex items-center gap-1 text-signal-buy">
                        <ArrowUpRight className="h-3.5 w-3.5" />
                        <span className="text-sm font-bold tabular-nums">
                          +{m.delta.toFixed(2)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Losers */}
              <div>
                <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-signal-sell">
                  <TrendingDown className="h-3.5 w-3.5" />
                  Biggest Score Decreases
                </div>
                <div className="space-y-1">
                  {moversDown.map((m) => (
                    <div
                      key={m.ticker}
                      className="flex items-center justify-between rounded-md bg-signal-sell/5 px-3 py-2"
                    >
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-foreground">
                          {m.ticker}
                        </span>
                        <span className="text-xs tabular-nums text-muted-foreground">
                          {formatScore(m.previousScore)}
                        </span>
                        <Minus className="h-3 w-3 text-muted-foreground/50" />
                        <span className="text-xs tabular-nums text-foreground font-medium">
                          {formatScore(m.currentScore)}
                        </span>
                      </div>
                      <div className="flex items-center gap-1 text-signal-sell">
                        <ArrowDownRight className="h-3.5 w-3.5" />
                        <span className="text-sm font-bold tabular-nums">
                          {m.delta.toFixed(2)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
