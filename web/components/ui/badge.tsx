import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2.5 py-0.5 text-xs font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-primary text-primary-foreground",
        secondary:
          "border-transparent bg-secondary text-secondary-foreground",
        destructive:
          "border-transparent bg-destructive text-destructive-foreground",
        outline: "text-foreground",
        buy: "border-signal-buy/20 bg-signal-buy/10 text-signal-buy",
        sell: "border-signal-sell/20 bg-signal-sell/10 text-signal-sell",
        hold: "border-signal-hold/20 bg-signal-hold/10 text-signal-hold",
        caution: "border-signal-caution/20 bg-signal-caution/10 text-signal-caution",
        info: "border-signal-info/20 bg-signal-info/10 text-signal-info",
        bull: "border-regime-bull/20 bg-regime-bull/10 text-regime-bull",
        bear: "border-regime-bear/20 bg-regime-bear/10 text-regime-bear",
        sideways: "border-regime-sideways/20 bg-regime-sideways/10 text-regime-sideways",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return (
    <div className={cn(badgeVariants({ variant }), className)} {...props} />
  );
}

export { Badge, badgeVariants };
