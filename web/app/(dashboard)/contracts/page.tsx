"use client";

import { useMemo } from "react";
import Link from "next/link";
import {
  FileText,
  Building2,
  TrendingUp,
  TrendingDown,
  DollarSign,
  Shield,
  ArrowUpRight,
  ArrowDownRight,
  Minus,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  useContracts,
  useContractMomentum,
  useContractLeaders,
  useAgencyBreakdown,
} from "@/hooks/use-contracts";
import { cn, formatCurrency } from "@/lib/utils";
import type { ContractAward, MomentumEntry } from "@/lib/api";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Format large currency values in compact form: $1.2B, $45.2M, $320K */
function fmtCompact(value: number): string {
  if (Math.abs(value) >= 1_000_000_000) {
    return `$${(value / 1_000_000_000).toFixed(1)}B`;
  }
  return formatCurrency(value, { compact: true });
}

function impactVariant(score: number): "buy" | "caution" | "secondary" {
  if (score >= 0.7) return "buy";
  if (score >= 0.4) return "caution";
  return "secondary";
}

function velocityIcon(v: MomentumEntry["velocity"]) {
  switch (v) {
    case "accelerating":
      return <ArrowUpRight className="h-4 w-4 text-signal-buy" />;
    case "decelerating":
      return <ArrowDownRight className="h-4 w-4 text-signal-sell" />;
    default:
      return <Minus className="h-4 w-4 text-muted-foreground" />;
  }
}

// ---------------------------------------------------------------------------
// Skeleton helpers
// ---------------------------------------------------------------------------

function StatSkeleton() {
  return (
    <Card>
      <CardHeader className="p-4 pb-2">
        <div className="h-3.5 w-24 animate-pulse rounded bg-muted" />
      </CardHeader>
      <CardContent className="p-4 pt-0">
        <div className="h-7 w-32 animate-pulse rounded bg-muted" />
        <div className="mt-2 h-3 w-20 animate-pulse rounded bg-muted" />
      </CardContent>
    </Card>
  );
}

function TableRowSkeleton() {
  return (
    <tr className="border-b border-border/30">
      {Array.from({ length: 5 }).map((_, i) => (
        <td key={i} className="py-2.5 pr-3">
          <div className="h-4 w-full max-w-[100px] animate-pulse rounded bg-muted" />
        </td>
      ))}
    </tr>
  );
}

function ListItemSkeleton() {
  return (
    <div className="flex items-center gap-3 py-2.5">
      <div className="h-4 w-6 animate-pulse rounded bg-muted" />
      <div className="flex-1 space-y-1.5">
        <div className="h-4 w-20 animate-pulse rounded bg-muted" />
        <div className="h-3 w-32 animate-pulse rounded bg-muted" />
      </div>
      <div className="h-4 w-16 animate-pulse rounded bg-muted" />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function ContractsPage() {
  const { contracts, periodValue, isLoading: contractsLoading } = useContracts({ limit: 15 });
  const { momentum, isLoading: momentumLoading } = useContractMomentum({ limit: 5 });
  const { leaders, topAgency, isLoading: leadersLoading } = useContractLeaders(30);
  const { agencies, isLoading: agenciesLoading } = useAgencyBreakdown();

  // Derived stats
  const newAwards7d = useMemo(() => {
    const sevenDaysAgo = Date.now() - 7 * 86_400_000;
    return contracts.filter(
      (c) => new Date(c.award_date).getTime() > sevenDaysAgo
    ).length;
  }, [contracts]);

  const topContractor = useMemo(() => {
    if (momentum.length === 0) return null;
    return momentum[0];
  }, [momentum]);

  const isLoading = contractsLoading || momentumLoading || leadersLoading;

  // Max agency count for bar width calculation
  const maxAgencyCount = useMemo(
    () => Math.max(...agencies.map((a) => a.count), 1),
    [agencies]
  );

  return (
    <div className="space-y-6">
      {/* Page header */}
      <div>
        <h1 className="text-2xl font-bold text-foreground">
          Government Contracts
        </h1>
        <p className="text-sm text-muted-foreground">
          Track government contract awards, defense spending, and their impact on
          trading signals
        </p>
      </div>

      {/* ----------------------------------------------------------------- */}
      {/* Top stats row                                                      */}
      {/* ----------------------------------------------------------------- */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {isLoading ? (
          <>
            <StatSkeleton />
            <StatSkeleton />
            <StatSkeleton />
            <StatSkeleton />
          </>
        ) : (
          <>
            {/* Total Contract Value (30d) */}
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs">
                  <DollarSign className="h-3.5 w-3.5" />
                  Contract Value (30d)
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-0">
                <span className="tabular-nums text-2xl font-bold text-foreground">
                  {fmtCompact(periodValue)}
                </span>
                <p className="mt-1 text-xs text-muted-foreground">
                  {contracts.length} awards tracked
                </p>
              </CardContent>
            </Card>

            {/* New Awards (7d) */}
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs">
                  <FileText className="h-3.5 w-3.5" />
                  New Awards (7d)
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-0">
                <div className="flex items-center gap-2">
                  <span className="tabular-nums text-2xl font-bold text-foreground">
                    {newAwards7d}
                  </span>
                  <Badge variant="buy" className="text-xs">
                    <TrendingUp className="mr-0.5 h-3 w-3" />
                    active
                  </Badge>
                </div>
              </CardContent>
            </Card>

            {/* Top Agency */}
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs">
                  <Building2 className="h-3.5 w-3.5" />
                  Top Agency
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-0">
                <span className="text-sm font-semibold text-foreground leading-tight">
                  {topAgency.name}
                </span>
                <p className="mt-1 text-xs text-muted-foreground">
                  {topAgency.count} awards this period
                </p>
              </CardContent>
            </Card>

            {/* Top Contractor */}
            <Card>
              <CardHeader className="p-4 pb-2">
                <CardTitle className="flex items-center gap-1.5 text-xs">
                  <Shield className="h-3.5 w-3.5" />
                  Top Contractor
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-0">
                {topContractor ? (
                  <>
                    <Link
                      href={`/stocks/${topContractor.ticker}`}
                      className="font-mono text-lg font-bold text-foreground hover:text-primary transition-colors"
                    >
                      {topContractor.ticker}
                    </Link>
                    <div className="mt-1 flex items-center gap-1 text-xs text-muted-foreground">
                      {velocityIcon(topContractor.velocity)}
                      <span>
                        {fmtCompact(topContractor.total_value_30d)} / 30d
                      </span>
                    </div>
                  </>
                ) : (
                  <span className="text-sm text-muted-foreground">--</span>
                )}
              </CardContent>
            </Card>
          </>
        )}
      </div>

      {/* ----------------------------------------------------------------- */}
      {/* Main content: two columns                                          */}
      {/* ----------------------------------------------------------------- */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Left column: Recent Contract Awards table */}
        <div className="lg:col-span-2">
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <FileText className="h-4 w-4 text-primary" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Recent Contract Awards
              </CardTitle>
              <span className="ml-auto text-xs text-muted-foreground tabular-nums">
                {contracts.length} results
              </span>
            </CardHeader>
            <CardContent className="p-4 pt-0">
              {contractsLoading ? (
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="border-b border-border text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        <th className="pb-2 pr-3">Date</th>
                        <th className="pb-2 pr-3">Recipient</th>
                        <th className="pb-2 pr-3">Agency</th>
                        <th className="pb-2 pr-3 text-right">Amount</th>
                        <th className="pb-2 text-right">Impact</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Array.from({ length: 8 }).map((_, i) => (
                        <TableRowSkeleton key={i} />
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : contracts.length === 0 ? (
                <p className="py-8 text-center text-sm text-muted-foreground">
                  No contract awards found
                </p>
              ) : (
                <ContractsTable contracts={contracts} />
              )}
            </CardContent>
          </Card>
        </div>

        {/* Right column: Momentum Leaders + Agency Breakdown */}
        <div className="space-y-6">
          {/* Momentum Leaders */}
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <TrendingUp className="h-4 w-4 text-signal-buy" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Momentum Leaders
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 pt-0">
              {momentumLoading ? (
                <div className="divide-y divide-border/30">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <ListItemSkeleton key={i} />
                  ))}
                </div>
              ) : momentum.length === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">
                  No momentum data
                </p>
              ) : (
                <div className="divide-y divide-border/30">
                  {momentum.map((entry, idx) => (
                    <MomentumRow key={entry.ticker} entry={entry} rank={idx + 1} />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* Agency Breakdown */}
          <Card>
            <CardHeader className="flex flex-row items-center gap-2 p-4">
              <Building2 className="h-4 w-4 text-muted-foreground" />
              <CardTitle className="text-sm font-semibold text-foreground">
                Agency Breakdown
              </CardTitle>
            </CardHeader>
            <CardContent className="p-4 pt-0">
              {agenciesLoading ? (
                <div className="space-y-3">
                  {Array.from({ length: 5 }).map((_, i) => (
                    <div key={i} className="space-y-1.5">
                      <div className="h-3 w-28 animate-pulse rounded bg-muted" />
                      <div className="h-2.5 w-full animate-pulse rounded bg-muted" />
                    </div>
                  ))}
                </div>
              ) : (
                <div className="space-y-3">
                  {agencies.map((a) => (
                    <AgencyBar
                      key={a.agency}
                      agency={a.agency}
                      count={a.count}
                      value={a.total_value}
                      maxCount={maxAgencyCount}
                    />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function ContractsTable({ contracts }: { contracts: ContractAward[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full" role="grid">
        <thead>
          <tr className="border-b border-border text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            <th className="pb-2 pr-3">Date</th>
            <th className="pb-2 pr-3">Recipient</th>
            <th className="pb-2 pr-3">Agency</th>
            <th className="pb-2 pr-3 text-right">Amount</th>
            <th className="pb-2 text-right">Impact</th>
          </tr>
        </thead>
        <tbody>
          {contracts.map((c) => {
            const date = new Date(c.award_date);
            const dateStr = date.toLocaleDateString("en-US", {
              month: "short",
              day: "numeric",
            });

            return (
              <tr
                key={c.id}
                className="border-b border-border/30 transition-colors hover:bg-accent/30"
              >
                {/* Date */}
                <td className="whitespace-nowrap py-2.5 pr-3 text-xs text-muted-foreground tabular-nums">
                  {dateStr}
                </td>

                {/* Recipient / Ticker */}
                <td className="py-2.5 pr-3">
                  <div className="flex flex-col">
                    {c.ticker ? (
                      <Link
                        href={`/stocks/${c.ticker}`}
                        className="font-mono text-sm font-semibold text-foreground hover:text-primary transition-colors"
                      >
                        {c.ticker}
                      </Link>
                    ) : (
                      <span className="text-sm font-semibold text-foreground">
                        {c.recipient}
                      </span>
                    )}
                    <span className="text-xs text-muted-foreground truncate max-w-[180px]">
                      {c.ticker ? c.recipient : c.description}
                    </span>
                  </div>
                </td>

                {/* Agency */}
                <td className="py-2.5 pr-3">
                  <span className="text-xs text-muted-foreground">
                    {c.sub_agency || c.agency}
                  </span>
                </td>

                {/* Amount */}
                <td className="whitespace-nowrap py-2.5 pr-3 text-right">
                  <span className="tabular-nums text-sm font-semibold text-foreground">
                    {fmtCompact(c.amount)}
                  </span>
                </td>

                {/* Impact Score */}
                <td className="py-2.5 text-right">
                  <Badge
                    variant={impactVariant(c.impact_score)}
                    className="text-xs tabular-nums"
                  >
                    {c.impact_score.toFixed(2)}
                  </Badge>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function MomentumRow({
  entry,
  rank,
}: {
  entry: MomentumEntry;
  rank: number;
}) {
  return (
    <div className="flex items-center gap-3 py-2.5">
      {/* Rank */}
      <span className="w-5 text-center text-xs font-bold text-muted-foreground tabular-nums">
        {rank}
      </span>

      {/* Ticker + meta */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <Link
            href={`/stocks/${entry.ticker}`}
            className="font-mono text-sm font-semibold text-foreground hover:text-primary transition-colors"
          >
            {entry.ticker}
          </Link>
          <span className="text-xs text-muted-foreground truncate">
            {entry.sector}
          </span>
        </div>
        <div className="mt-0.5 flex items-center gap-3 text-xs text-muted-foreground tabular-nums">
          <span>{entry.contract_count_30d} contracts</span>
          <span>{fmtCompact(entry.total_value_30d)}</span>
        </div>
      </div>

      {/* Velocity indicator */}
      <div className="flex items-center gap-1">
        {velocityIcon(entry.velocity)}
        <span
          className={cn(
            "text-xs font-medium",
            entry.velocity === "accelerating"
              ? "text-signal-buy"
              : entry.velocity === "decelerating"
                ? "text-signal-sell"
                : "text-muted-foreground"
          )}
        >
          {entry.velocity === "accelerating"
            ? "Accel"
            : entry.velocity === "decelerating"
              ? "Decel"
              : "Steady"}
        </span>
      </div>
    </div>
  );
}

function AgencyBar({
  agency,
  count,
  value,
  maxCount,
}: {
  agency: string;
  count: number;
  value: number;
  maxCount: number;
}) {
  const pct = Math.round((count / maxCount) * 100);

  return (
    <div>
      <div className="flex items-baseline justify-between mb-1">
        <span className="text-xs font-medium text-foreground truncate max-w-[60%]">
          {agency}
        </span>
        <span className="text-xs text-muted-foreground tabular-nums ml-2 shrink-0">
          {count} awards &middot; {fmtCompact(value)}
        </span>
      </div>
      <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
        <div
          className="h-full rounded-full bg-primary transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
