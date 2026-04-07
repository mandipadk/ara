"use client";

import { useState, useMemo, useCallback } from "react";
import Link from "next/link";
import {
  useReactTable,
  getCoreRowModel,
  getSortedRowModel,
  getFilteredRowModel,
  flexRender,
  type ColumnDef,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowUpDown, ArrowUp, ArrowDown, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { AnalysisSnapshot } from "@/lib/supabase";
import {
  cn,
  formatCurrency,
  formatPercent,
  formatNumber,
  getConfidenceLevel,
} from "@/lib/utils";

interface StockTableProps {
  data: AnalysisSnapshot[];
  isLoading?: boolean;
}

export function StockTable({ data, isLoading = false }: StockTableProps) {
  const [sorting, setSorting] = useState<SortingState>([
    { id: "composite_score", desc: true },
  ]);
  const [globalFilter, setGlobalFilter] = useState("");

  const columns = useMemo<ColumnDef<AnalysisSnapshot>[]>(
    () => [
      {
        accessorKey: "ticker",
        header: "Ticker",
        size: 90,
        cell: ({ row }) => (
          <Link
            href={`/stocks/${row.original.ticker}`}
            className="font-mono text-sm font-semibold text-foreground hover:text-primary"
          >
            {row.original.ticker}
          </Link>
        ),
      },
      {
        accessorKey: "price",
        header: "Price",
        size: 100,
        cell: ({ row }) => (
          <span className="tabular-nums text-sm text-foreground">
            {formatCurrency(row.original.price ?? 0)}
          </span>
        ),
      },
      {
        accessorKey: "change_pct",
        header: "Change%",
        size: 90,
        cell: ({ row }) => {
          const val = row.original.change_pct;
          return (
            <span
              className={cn(
                "tabular-nums text-sm font-medium",
                (val ?? 0) > 0 ? "text-signal-buy" : (val ?? 0) < 0 ? "text-signal-sell" : "text-muted-foreground"
              )}
            >
              {formatPercent(val ?? 0)}
            </span>
          );
        },
      },
      {
        accessorKey: "composite_score",
        header: "Score",
        size: 80,
        cell: ({ row }) => {
          const val = row.original.composite_score;
          return (
            <span
              className={cn(
                "tabular-nums text-sm font-semibold",
                val > 0.3 ? "text-signal-buy" : val < -0.3 ? "text-signal-sell" : "text-muted-foreground"
              )}
            >
              {val > 0 ? "+" : ""}
              {formatNumber(val)}
            </span>
          );
        },
      },
      {
        accessorKey: "signal",
        header: "Signal",
        size: 80,
        cell: ({ row }) => {
          const signalVariant =
            row.original.signal === "buy"
              ? "buy"
              : row.original.signal === "sell"
                ? "sell"
                : "hold";
          return (
            <Badge variant={signalVariant} className="text-xs">
              {row.original.signal.toUpperCase()}
            </Badge>
          );
        },
      },
      {
        accessorKey: "confidence",
        header: "Conf.",
        size: 70,
        cell: ({ row }) => {
          const level = getConfidenceLevel(row.original.confidence);
          const variant =
            level === "high" ? "buy" : level === "medium" ? "caution" : "secondary";
          return (
            <Badge variant={variant} className="text-xs">
              {(row.original.confidence * 100).toFixed(0)}%
            </Badge>
          );
        },
      },
      {
        accessorKey: "sector",
        header: "Sector",
        size: 140,
        cell: ({ row }) => (
          <span className="text-xs text-muted-foreground">
            {row.original.sector}
          </span>
        ),
      },
      {
        accessorKey: "trend_z",
        header: "Trend Z",
        size: 80,
        cell: ({ row }) => <ZScoreCell value={row.original.trend_z} />,
      },
      {
        accessorKey: "momentum_z",
        header: "Mom Z",
        size: 80,
        cell: ({ row }) => <ZScoreCell value={row.original.momentum_z} />,
      },
      {
        accessorKey: "volume_z",
        header: "Vol Z",
        size: 80,
        cell: ({ row }) => <ZScoreCell value={row.original.volume_z} />,
      },
    ],
    []
  );

  const table = useReactTable({
    data,
    columns,
    state: {
      sorting,
      globalFilter,
    },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    globalFilterFn: (row, _columnId, filterValue: string) => {
      const search = filterValue.toLowerCase();
      return (
        row.original.ticker.toLowerCase().includes(search) ||
        (row.original.sector?.toLowerCase().includes(search) ?? false)
      );
    },
  });

  const handleSearchChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      setGlobalFilter(e.target.value);
    },
    []
  );

  if (isLoading) {
    return <StockTableSkeleton />;
  }

  return (
    <div className="space-y-4">
      {/* Search */}
      <div className="relative">
        <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
        <input
          type="text"
          placeholder="Search by ticker, name, or sector..."
          value={globalFilter}
          onChange={handleSearchChange}
          className="h-10 w-full rounded-md border border-input bg-background pl-10 pr-4 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
          aria-label="Search stocks"
        />
      </div>

      {/* Table */}
      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full" role="grid">
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id} className="border-b border-border bg-card">
                {headerGroup.headers.map((header) => (
                  <th
                    key={header.id}
                    className="px-3 py-3 text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                    style={{ width: header.getSize() }}
                  >
                    {header.isPlaceholder ? null : (
                      <button
                        type="button"
                        className={cn(
                          "flex items-center gap-1 transition-colors hover:text-foreground",
                          header.column.getIsSorted() && "text-foreground"
                        )}
                        onClick={header.column.getToggleSortingHandler()}
                        aria-label={`Sort by ${flexRender(header.column.columnDef.header, header.getContext())}`}
                      >
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext()
                        )}
                        {header.column.getIsSorted() === "asc" ? (
                          <ArrowUp className="h-3 w-3" />
                        ) : header.column.getIsSorted() === "desc" ? (
                          <ArrowDown className="h-3 w-3" />
                        ) : (
                          <ArrowUpDown className="h-3 w-3 opacity-30" />
                        )}
                      </button>
                    )}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr
                key={row.id}
                className="border-b border-border/50 transition-colors hover:bg-accent/30"
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="px-3 py-2.5">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Row count */}
      <div className="text-xs text-muted-foreground">
        Showing {table.getFilteredRowModel().rows.length} of {data.length} stocks
      </div>
    </div>
  );
}

function ZScoreCell({ value }: { value: number }) {
  return (
    <span
      className={cn(
        "tabular-nums text-xs font-medium",
        value > 1 ? "text-signal-buy" : value < -1 ? "text-signal-sell" : "text-muted-foreground"
      )}
    >
      {value > 0 ? "+" : ""}
      {formatNumber(value)}
    </span>
  );
}

function StockTableSkeleton() {
  return (
    <div className="space-y-4">
      <div className="skeleton h-10 w-full rounded-md" />
      <div className="space-y-1">
        {Array.from({ length: 15 }).map((_, i) => (
          <div key={i} className="skeleton h-10 w-full rounded" aria-hidden="true" />
        ))}
      </div>
    </div>
  );
}
