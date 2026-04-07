"use client";

import { BarChart3 } from "lucide-react";
import { StockTable } from "@/components/stocks/stock-table";
import { useStocks } from "@/hooks/use-stocks";

export default function StocksPage() {
  const { stocks, isLoading } = useStocks();

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Stocks</h1>
          <p className="text-sm text-muted-foreground">
            Browse and analyze all tracked stocks with live score updates
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <BarChart3 className="h-4 w-4 text-muted-foreground" />
          <span className="text-sm text-muted-foreground">
            {stocks.length} stocks
          </span>
        </div>
      </div>

      {/* Stock table */}
      <StockTable data={stocks} isLoading={isLoading} />
    </div>
  );
}
