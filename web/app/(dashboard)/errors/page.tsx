"use client";

import { useState, useEffect, useCallback, useMemo } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  CheckCircle,
  EyeOff,
  Filter,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  getSupabaseBrowserClient,
  type ErrorGroup,
} from "@/lib/supabase";
import { api } from "@/lib/api";
import { formatRelativeTime, cn } from "@/lib/utils";

type StatusFilter = "all" | "open" | "resolved" | "ignored";
type SeverityFilter = "all" | "critical" | "error" | "warning" | "info";

/** Mock error data for development */
const MOCK_ERRORS: ErrorGroup[] = [
  {
    id: "1",
    error_type: "DataFetchError",
    message: "Polygon API rate limit exceeded",
    count: 12,
    first_seen: new Date(Date.now() - 86400000 * 3).toISOString(),
    last_seen: new Date(Date.now() - 3600000).toISOString(),
    status: "open",
    severity: "warning",
    sample_traceback:
      "Traceback (most recent call last):\n  File \"worker.py\", line 142, in fetch_data\n    response = await polygon.get_bars(ticker)\n  File \"polygon_client.py\", line 58, in get_bars\n    raise RateLimitError(\"429 Too Many Requests\")\nDataFetchError: Polygon API rate limit exceeded",
  },
  {
    id: "2",
    error_type: "ModelInferenceError",
    message: "Feature dimension mismatch in batch prediction",
    count: 3,
    first_seen: new Date(Date.now() - 86400000).toISOString(),
    last_seen: new Date(Date.now() - 7200000).toISOString(),
    status: "open",
    severity: "error",
    sample_traceback:
      "Traceback (most recent call last):\n  File \"model.py\", line 89, in predict_batch\n    predictions = model.predict(features)\n  File \"sklearn/base.py\", line 443, in predict\n    X = check_array(X)\nValueError: Feature dimension mismatch: expected 42, got 41",
  },
  {
    id: "3",
    error_type: "SupabaseWriteError",
    message: "Connection pool exhausted during signal write",
    count: 1,
    first_seen: new Date(Date.now() - 86400000 * 7).toISOString(),
    last_seen: new Date(Date.now() - 86400000 * 7).toISOString(),
    status: "resolved",
    severity: "critical",
    sample_traceback:
      "Traceback (most recent call last):\n  File \"signals.py\", line 56, in write_signals\n    await supabase.table('signals').insert(batch)\nSupabaseWriteError: Connection pool exhausted (max=10, active=10, waiting=25)",
  },
  {
    id: "4",
    error_type: "ContractFetchError",
    message: "SAM.gov API timeout after 30s",
    count: 8,
    first_seen: new Date(Date.now() - 86400000 * 5).toISOString(),
    last_seen: new Date(Date.now() - 86400000 * 2).toISOString(),
    status: "ignored",
    severity: "info",
    sample_traceback:
      "Traceback (most recent call last):\n  File \"contracts.py\", line 32, in fetch_contracts\n    response = await session.get(url, timeout=30)\nContractFetchError: SAM.gov API timeout after 30s",
  },
];

export default function ErrorsPage() {
  const [errors, setErrors] = useState<ErrorGroup[]>(MOCK_ERRORS);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>("all");
  const [isLoading, setIsLoading] = useState(false);

  const fetchErrors = useCallback(async () => {
    setIsLoading(true);
    try {
      const client = getSupabaseBrowserClient();
      const { data, error } = await client
        .from("error_groups")
        .select("*")
        .order("last_seen", { ascending: false });

      if (error) {
        console.warn("Using mock errors:", error.message);
        return;
      }

      if (data && data.length > 0) {
        setErrors(data as ErrorGroup[]);
      }
    } catch {
      console.warn("Error fetch failed, using mock data");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchErrors();
  }, [fetchErrors]);

  const filteredErrors = useMemo(() => {
    return errors.filter((err) => {
      if (statusFilter !== "all" && err.status !== statusFilter) return false;
      if (severityFilter !== "all" && err.severity !== severityFilter) return false;
      return true;
    });
  }, [errors, statusFilter, severityFilter]);

  const handleResolve = useCallback(
    async (errorId: string) => {
      try {
        await api.resolveError(errorId);
      } catch {
        // Optimistic update even if API fails in dev
      }
      setErrors((prev) =>
        prev.map((e) => (e.id === errorId ? { ...e, status: "resolved" as const } : e))
      );
    },
    []
  );

  const handleIgnore = useCallback(
    async (errorId: string) => {
      try {
        await api.ignoreError(errorId);
      } catch {
        // Optimistic update even if API fails in dev
      }
      setErrors((prev) =>
        prev.map((e) => (e.id === errorId ? { ...e, status: "ignored" as const } : e))
      );
    },
    []
  );

  const severityConfig: Record<string, { variant: "destructive" | "sell" | "caution" | "info"; label: string }> = {
    critical: { variant: "destructive", label: "Critical" },
    error: { variant: "sell", label: "Error" },
    warning: { variant: "caution", label: "Warning" },
    info: { variant: "info", label: "Info" },
  };

  const statusConfig: Record<string, { variant: "buy" | "secondary" | "outline"; label: string }> = {
    open: { variant: "outline", label: "Open" },
    resolved: { variant: "buy", label: "Resolved" },
    ignored: { variant: "secondary", label: "Ignored" },
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">Errors</h1>
          <p className="text-sm text-muted-foreground">
            Track and manage system errors grouped by type
          </p>
        </div>
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <AlertTriangle className="h-4 w-4" />
          {errors.filter((e) => e.status === "open").length} open
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1.5">
          <Filter className="h-3.5 w-3.5 text-muted-foreground" />
          <span className="text-xs text-muted-foreground">Status:</span>
        </div>
        {(["all", "open", "resolved", "ignored"] as const).map((status) => (
          <Button
            key={status}
            variant={statusFilter === status ? "secondary" : "ghost"}
            size="sm"
            className="text-xs"
            onClick={() => setStatusFilter(status)}
          >
            {status.charAt(0).toUpperCase() + status.slice(1)}
          </Button>
        ))}

        <div className="h-4 w-px bg-border" />

        <span className="text-xs text-muted-foreground">Severity:</span>
        {(["all", "critical", "error", "warning", "info"] as const).map((sev) => (
          <Button
            key={sev}
            variant={severityFilter === sev ? "secondary" : "ghost"}
            size="sm"
            className="text-xs"
            onClick={() => setSeverityFilter(sev)}
          >
            {sev.charAt(0).toUpperCase() + sev.slice(1)}
          </Button>
        ))}
      </div>

      {/* Error list */}
      {isLoading ? (
        <div className="space-y-2">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="skeleton h-20 w-full rounded-lg" aria-hidden="true" />
          ))}
        </div>
      ) : filteredErrors.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-16">
            <CheckCircle className="mb-3 h-8 w-8 text-signal-buy" />
            <p className="text-sm text-muted-foreground">No errors matching your filters</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2">
          {filteredErrors.map((error) => {
            const isExpanded = expandedId === error.id;
            const sevConfig = severityConfig[error.severity];
            const statConfig = statusConfig[error.status];

            return (
              <Card key={error.id} className={cn(isExpanded && "ring-1 ring-border")}>
                <CardContent className="p-0">
                  {/* Error row */}
                  <button
                    type="button"
                    className="flex w-full items-center gap-3 p-4 text-left transition-colors hover:bg-accent/30"
                    onClick={() => setExpandedId(isExpanded ? null : error.id)}
                    aria-expanded={isExpanded}
                    aria-label={`${error.error_type}: ${error.message}`}
                  >
                    {isExpanded ? (
                      <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" />
                    ) : (
                      <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />
                    )}

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-semibold text-foreground">
                          {error.error_type}
                        </span>
                        <Badge variant={sevConfig?.variant ?? "secondary"} className="text-xs">
                          {sevConfig?.label ?? error.severity}
                        </Badge>
                        <Badge variant={statConfig?.variant ?? "secondary"} className="text-xs">
                          {statConfig?.label ?? error.status}
                        </Badge>
                      </div>
                      <p className="mt-0.5 truncate text-sm text-muted-foreground">
                        {error.message}
                      </p>
                    </div>

                    <div className="shrink-0 text-right">
                      <div className="tabular-nums text-sm font-semibold text-foreground">
                        {error.count}x
                      </div>
                      <div className="text-xs text-muted-foreground">
                        {formatRelativeTime(error.last_seen)}
                      </div>
                    </div>
                  </button>

                  {/* Expanded details */}
                  {isExpanded && (
                    <div className="animate-fade-in border-t border-border p-4">
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div>
                          <p className="text-xs font-medium text-muted-foreground">
                            First Seen
                          </p>
                          <p className="text-sm text-foreground">
                            {formatRelativeTime(error.first_seen)}
                          </p>
                        </div>
                        <div>
                          <p className="text-xs font-medium text-muted-foreground">
                            Last Seen
                          </p>
                          <p className="text-sm text-foreground">
                            {formatRelativeTime(error.last_seen)}
                          </p>
                        </div>
                      </div>

                      {/* Traceback */}
                      <div className="mt-4">
                        <p className="mb-1 text-xs font-medium text-muted-foreground">
                          Sample Traceback
                        </p>
                        <pre className="overflow-x-auto rounded-md bg-background p-3 text-xs text-muted-foreground scrollbar-thin">
                          {error.sample_traceback}
                        </pre>
                      </div>

                      {/* Actions */}
                      {error.status === "open" && (
                        <div className="mt-4 flex gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleResolve(error.id)}
                          >
                            <CheckCircle className="mr-1.5 h-3.5 w-3.5" />
                            Mark Resolved
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => handleIgnore(error.id)}
                          >
                            <EyeOff className="mr-1.5 h-3.5 w-3.5" />
                            Ignore
                          </Button>
                        </div>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
