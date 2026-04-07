"use client";

import { useRef, useEffect, useCallback, useMemo } from "react";
import {
  Activity,
  Clock,
  Cpu,
  HardDrive,
  Zap,
  AlertTriangle,
  Timer,
  RefreshCw,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useMetrics } from "@/hooks/use-metrics";
import { useBotStatus } from "@/hooks/use-bot-status";
import { formatRelativeTime, formatNumber, cn } from "@/lib/utils";

export default function MetricsPage() {
  const { metrics, isLoading, refetch } = useMetrics();
  const { botStatus, isActive } = useBotStatus();

  const uptimeFormatted = useMemo(() => {
    const seconds = metrics.uptime_seconds;
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor((seconds % 86400) / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    if (days > 0) return `${days}d ${hours}h ${mins}m`;
    if (hours > 0) return `${hours}h ${mins}m`;
    return `${mins}m`;
  }, [metrics.uptime_seconds]);

  const handleRefresh = useCallback(() => {
    refetch();
  }, [refetch]);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-foreground">System Metrics</h1>
          <p className="text-sm text-muted-foreground">
            Monitor system health, performance, and trading activity
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5">
            <div
              className={cn(
                "h-2 w-2 rounded-full",
                isActive ? "bg-signal-buy animate-pulse-live" : "bg-signal-hold"
              )}
            />
            <span className="text-xs text-muted-foreground">
              {isActive ? "Live" : "Offline"}
            </span>
          </div>
          <Button variant="outline" size="sm" onClick={handleRefresh}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </div>

      {/* System metrics cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <MetricCard
          icon={<Clock className="h-4 w-4" />}
          label="Uptime"
          value={uptimeFormatted}
          isLoading={isLoading}
        />
        <MetricCard
          icon={<HardDrive className="h-4 w-4" />}
          label="Memory Usage"
          value={`${formatNumber(metrics.memory_usage_mb, 0)} MB`}
          isLoading={isLoading}
        />
        <MetricCard
          icon={<Cpu className="h-4 w-4" />}
          label="CPU"
          value={`${formatNumber(metrics.cpu_percent, 1)}%`}
          isLoading={isLoading}
          alert={metrics.cpu_percent > 80}
        />
        <MetricCard
          icon={<Activity className="h-4 w-4" />}
          label="Requests"
          value={formatNumber(metrics.request_count, 0)}
          isLoading={isLoading}
        />
      </div>

      {/* Trading metrics cards */}
      <div>
        <h2 className="mb-3 text-sm font-semibold text-muted-foreground">
          Trading Activity
        </h2>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <MetricCard
            icon={<Timer className="h-4 w-4" />}
            label="Last Poll"
            value={
              metrics.last_poll_at
                ? formatRelativeTime(metrics.last_poll_at)
                : "Never"
            }
            isLoading={isLoading}
          />
          <MetricCard
            icon={<Activity className="h-4 w-4" />}
            label="Poll Duration"
            value={`${formatNumber(metrics.last_poll_duration_ms, 0)}ms`}
            isLoading={isLoading}
            alert={metrics.last_poll_duration_ms > 10000}
          />
          <MetricCard
            icon={<Zap className="h-4 w-4" />}
            label="Signals Today"
            value={String(metrics.signals_today)}
            isLoading={isLoading}
          />
          <MetricCard
            icon={<AlertTriangle className="h-4 w-4" />}
            label="Errors Today"
            value={String(metrics.errors_today)}
            isLoading={isLoading}
            alert={metrics.errors_today > 0}
          />
        </div>
      </div>

      {/* Latency chart */}
      <Card>
        <CardHeader className="p-4">
          <CardTitle className="text-sm font-semibold text-foreground">
            Request Latency (Last 50 Requests)
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <LatencyChart data={metrics.latency_history} />
        </CardContent>
      </Card>

      {/* Bot status detail */}
      {botStatus && (
        <Card>
          <CardHeader className="p-4">
            <CardTitle className="text-sm font-semibold text-foreground">
              Bot Status Detail
            </CardTitle>
          </CardHeader>
          <CardContent className="p-4 pt-0">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <StatusItem label="Status" value={botStatus.polling_active ? "active" : "inactive"}>
                <Badge variant={isActive ? "buy" : "sell"}>
                  {botStatus.polling_active ? "Active" : "Inactive"}
                </Badge>
              </StatusItem>
              <StatusItem
                label="Data Source"
                value={botStatus.data_source}
              />
              <StatusItem
                label="Model Version"
                value={botStatus.model_version}
              />
              <StatusItem label="Regime" value={botStatus.market_regime}>
                <Badge
                  variant={
                    botStatus.market_regime === "bull"
                      ? "bull"
                      : botStatus.market_regime === "bear"
                        ? "bear"
                        : "sideways"
                  }
                >
                  {botStatus.market_regime}
                </Badge>
              </StatusItem>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Auto-refresh notice */}
      <p className="text-center text-xs text-muted-foreground">
        Metrics refresh automatically every 30 seconds
      </p>
    </div>
  );
}

// ----- Sub-components -----

function MetricCard({
  icon,
  label,
  value,
  isLoading,
  alert = false,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  isLoading: boolean;
  alert?: boolean;
}) {
  return (
    <Card className={cn(alert && "border-signal-sell/30")}>
      <CardContent className="p-4">
        <div className="flex items-center gap-2 text-muted-foreground">
          {icon}
          <span className="text-xs font-medium">{label}</span>
          {alert && (
            <div className="h-1.5 w-1.5 rounded-full bg-signal-sell animate-pulse-live" />
          )}
        </div>
        {isLoading ? (
          <div className="skeleton mt-2 h-7 w-20 rounded" />
        ) : (
          <p className="mt-2 tabular-nums text-xl font-bold text-foreground">
            {value}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function StatusItem({
  label,
  value,
  children,
}: {
  label: string;
  value: string;
  children?: React.ReactNode;
}) {
  return (
    <div>
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      {children ?? (
        <p className="mt-0.5 font-mono text-sm text-foreground">{value}</p>
      )}
    </div>
  );
}

/** Simple SVG line chart for latency history */
function LatencyChart({ data }: { data: number[] }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || data.length === 0) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    canvas.width = rect.width * dpr;
    canvas.height = rect.height * dpr;
    ctx.scale(dpr, dpr);

    const width = rect.width;
    const height = rect.height;
    const padding = { top: 10, right: 10, bottom: 24, left: 50 };
    const chartWidth = width - padding.left - padding.right;
    const chartHeight = height - padding.top - padding.bottom;

    const maxVal = Math.max(...data) * 1.1;
    const minVal = Math.min(...data) * 0.9;
    const range = maxVal - minVal || 1;

    // Clear
    ctx.clearRect(0, 0, width, height);

    // Draw grid lines
    ctx.strokeStyle = "rgba(255, 255, 255, 0.04)";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = padding.top + (chartHeight / 4) * i;
      ctx.beginPath();
      ctx.moveTo(padding.left, y);
      ctx.lineTo(width - padding.right, y);
      ctx.stroke();

      // Label
      const val = maxVal - (range / 4) * i;
      ctx.fillStyle = "rgba(255, 255, 255, 0.3)";
      ctx.font = "10px system-ui";
      ctx.textAlign = "right";
      ctx.fillText(`${Math.round(val)}ms`, padding.left - 8, y + 3);
    }

    // Draw line
    ctx.strokeStyle = "#3b82f6";
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();

    data.forEach((val, i) => {
      const x = padding.left + (i / (data.length - 1)) * chartWidth;
      const y = padding.top + ((maxVal - val) / range) * chartHeight;
      if (i === 0) {
        ctx.moveTo(x, y);
      } else {
        ctx.lineTo(x, y);
      }
    });

    ctx.stroke();

    // Draw gradient fill
    const gradient = ctx.createLinearGradient(0, padding.top, 0, height - padding.bottom);
    gradient.addColorStop(0, "rgba(59, 130, 246, 0.15)");
    gradient.addColorStop(1, "rgba(59, 130, 246, 0)");

    ctx.lineTo(padding.left + chartWidth, padding.top + chartHeight);
    ctx.lineTo(padding.left, padding.top + chartHeight);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();

    // Average line
    const avg = data.reduce((a, b) => a + b, 0) / data.length;
    const avgY = padding.top + ((maxVal - avg) / range) * chartHeight;
    ctx.strokeStyle = "rgba(234, 179, 8, 0.4)";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(padding.left, avgY);
    ctx.lineTo(width - padding.right, avgY);
    ctx.stroke();
    ctx.setLineDash([]);

    // Avg label
    ctx.fillStyle = "rgba(234, 179, 8, 0.7)";
    ctx.font = "10px system-ui";
    ctx.textAlign = "left";
    ctx.fillText(`avg: ${Math.round(avg)}ms`, width - padding.right - 70, avgY - 5);
  }, [data]);

  if (data.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center">
        <p className="text-sm text-muted-foreground">No latency data available</p>
      </div>
    );
  }

  return (
    <canvas
      ref={canvasRef}
      className="h-48 w-full"
      style={{ width: "100%", height: "192px" }}
      role="img"
      aria-label="Latency history chart"
    />
  );
}
