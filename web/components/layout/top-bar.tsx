"use client";

import { Menu, LogOut } from "lucide-react";
import { signOut, useSession } from "next-auth/react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useBotStatus } from "@/hooks/use-bot-status";
import { cn } from "@/lib/utils";

interface TopBarProps {
  onMenuClick: () => void;
}

export function TopBar({ onMenuClick }: TopBarProps) {
  const { data: session } = useSession();
  const { botStatus, isActive } = useBotStatus();

  const regime = botStatus?.market_regime ?? "unknown";

  const regimeVariant = (
    regime === "bull" ? "bull" : regime === "bear" ? "bear" : regime === "sideways" ? "sideways" : "secondary"
  ) as "bull" | "bear" | "sideways" | "secondary";

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-4 border-b border-border bg-card/80 px-4 backdrop-blur-sm lg:px-6">
      {/* Mobile menu button */}
      <Button
        variant="ghost"
        size="icon"
        className="lg:hidden"
        onClick={onMenuClick}
        aria-label="Open menu"
      >
        <Menu className="h-5 w-5" />
      </Button>

      {/* Bot status */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <div
            className={cn(
              "h-2.5 w-2.5 rounded-full",
              isActive
                ? "bg-signal-buy animate-pulse-live"
                : "bg-signal-hold"
            )}
            aria-label={isActive ? "Bot is active" : "Bot is inactive"}
          />
          <span className="text-sm font-medium text-foreground">
            {isActive ? "Live" : "Offline"}
          </span>
        </div>

        {botStatus && (
          <>
            <div className="hidden h-4 w-px bg-border sm:block" />
            <Badge variant={regimeVariant} className="hidden sm:inline-flex">
              {regime.charAt(0).toUpperCase() + regime.slice(1)} Market
            </Badge>
          </>
        )}
      </div>

      {/* Spacer */}
      <div className="flex-1" />

      {/* Right side */}
      <div className="flex items-center gap-3">
        {botStatus && (
          <span className="hidden text-xs text-muted-foreground md:inline">
            {botStatus.signals_today} signals today
          </span>
        )}

        {/* User avatar / email */}
        {session?.user && (
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary/20 text-sm font-semibold text-primary">
              {session.user.email?.charAt(0).toUpperCase() ?? "U"}
            </div>
            <span className="hidden text-sm text-muted-foreground lg:inline">
              {session.user.email}
            </span>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => signOut({ callbackUrl: "/login" })}
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        )}
      </div>
    </header>
  );
}
