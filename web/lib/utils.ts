import { type ClassValue, clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import { formatDistanceToNowStrict } from "date-fns";

/** Merge class names with Tailwind conflict resolution */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/** Format a number as USD currency */
export function formatCurrency(
  value: number,
  opts?: { compact?: boolean }
): string {
  if (opts?.compact && Math.abs(value) >= 1_000_000) {
    return `$${(value / 1_000_000).toFixed(1)}M`;
  }
  if (opts?.compact && Math.abs(value) >= 1_000) {
    return `$${(value / 1_000).toFixed(1)}K`;
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(value);
}

/** Format a number as a percentage */
export function formatPercent(value: number, decimals = 2): string {
  const sign = value >= 0 ? "+" : "";
  return `${sign}${value.toFixed(decimals)}%`;
}

/** Format a number with locale-aware separators */
export function formatNumber(value: number, decimals = 2): string {
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

/** Format a timestamp as relative time (e.g., "2 minutes ago") */
export function formatRelativeTime(date: Date | string | number): string {
  const d = typeof date === "string" || typeof date === "number" ? new Date(date) : date;
  return formatDistanceToNowStrict(d, { addSuffix: true });
}

/** Signal type to color mapping */
export function getSignalColor(
  signal: "buy" | "sell" | "hold" | string
): string {
  switch (signal.toLowerCase()) {
    case "buy":
      return "text-signal-buy";
    case "sell":
      return "text-signal-sell";
    case "hold":
      return "text-signal-hold";
    default:
      return "text-muted-foreground";
  }
}

/** Signal type to background color mapping */
export function getSignalBgColor(
  signal: "buy" | "sell" | "hold" | string
): string {
  switch (signal.toLowerCase()) {
    case "buy":
      return "bg-signal-buy/10 text-signal-buy border-signal-buy/20";
    case "sell":
      return "bg-signal-sell/10 text-signal-sell border-signal-sell/20";
    case "hold":
      return "bg-signal-hold/10 text-signal-hold border-signal-hold/20";
    default:
      return "bg-muted text-muted-foreground";
  }
}

/** Regime to color mapping */
export function getRegimeColor(
  regime: "bull" | "bear" | "sideways" | string
): string {
  switch (regime.toLowerCase()) {
    case "bull":
      return "bg-regime-bull/10 text-regime-bull border-regime-bull/20";
    case "bear":
      return "bg-regime-bear/10 text-regime-bear border-regime-bear/20";
    case "sideways":
      return "bg-regime-sideways/10 text-regime-sideways border-regime-sideways/20";
    default:
      return "bg-muted text-muted-foreground";
  }
}

/** Confidence level from a numeric score (0-1) */
export type ConfidenceLevel = "high" | "medium" | "low";

export function getConfidenceLevel(score: number): ConfidenceLevel {
  if (score >= 0.75) return "high";
  if (score >= 0.5) return "medium";
  return "low";
}

/** Confidence level to color mapping */
export function getConfidenceColor(level: ConfidenceLevel): string {
  switch (level) {
    case "high":
      return "text-signal-buy";
    case "medium":
      return "text-signal-caution";
    case "low":
      return "text-signal-hold";
  }
}

/** Clamp a number between min and max */
export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

/** Generate a deterministic color from a string (for sector badges etc.) */
export function stringToColor(str: string): string {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = str.charCodeAt(i) + ((hash << 5) - hash);
  }
  const hue = Math.abs(hash) % 360;
  return `hsl(${hue}, 50%, 50%)`;
}
