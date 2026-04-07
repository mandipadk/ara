"use client";

import { useState, useCallback, type FormEvent } from "react";
import { signIn } from "next-auth/react";
import { useSearchParams } from "next/navigation";
import { Mail, Loader2, CheckCircle, ShieldCheck } from "lucide-react";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

export default function LoginPage() {
  const searchParams = useSearchParams();
  const isVerifyPage = searchParams.get("verify") === "true";
  const errorParam = searchParams.get("error");

  const [email, setEmail] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSent, setIsSent] = useState(isVerifyPage);

  const handleSubmit = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      if (!email.trim() || isSubmitting) return;

      setIsSubmitting(true);
      try {
        await signIn("email", {
          email: email.trim().toLowerCase(),
          redirect: false,
          callbackUrl: "/",
        });
        setIsSent(true);
      } catch {
        // Error will be shown via errorParam
      } finally {
        setIsSubmitting(false);
      }
    },
    [email, isSubmitting]
  );

  return (
    <div className="space-y-6">
      {/* Logo / Branding */}
      <div className="text-center">
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-primary font-bold text-primary-foreground text-2xl">
          A
        </div>
        <h1 className="mt-4 text-2xl font-bold text-foreground">Ara</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Trading Signal Dashboard
        </p>
      </div>

      <Card>
        <CardHeader className="pb-4 text-center">
          <div className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>Invite-only access</span>
          </div>
        </CardHeader>
        <CardContent>
          {isSent ? (
            /* Success state */
            <div className="space-y-4 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-signal-buy/10">
                <CheckCircle className="h-6 w-6 text-signal-buy" />
              </div>
              <div>
                <h2 className="text-base font-semibold text-foreground">
                  Check your email
                </h2>
                <p className="mt-1 text-sm text-muted-foreground">
                  We sent a magic link to{" "}
                  <span className="font-medium text-foreground">{email || "your email"}</span>.
                  Click the link to sign in.
                </p>
              </div>
              <Button
                variant="ghost"
                className="text-xs"
                onClick={() => setIsSent(false)}
              >
                Use a different email
              </Button>
            </div>
          ) : (
            /* Login form */
            <form onSubmit={handleSubmit} className="space-y-4">
              {errorParam === "AccessDenied" && (
                <div className="rounded-md border border-signal-sell/20 bg-signal-sell/10 px-3 py-2 text-center text-xs text-signal-sell">
                  This email is not on the invite list.
                </div>
              )}
              {errorParam && errorParam !== "AccessDenied" && (
                <div className="rounded-md border border-signal-caution/20 bg-signal-caution/10 px-3 py-2 text-center text-xs text-signal-caution">
                  Something went wrong. Please try again.
                </div>
              )}

              <div className="space-y-2">
                <label
                  htmlFor="email"
                  className="text-sm font-medium text-foreground"
                >
                  Email address
                </label>
                <div className="relative">
                  <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <input
                    id="email"
                    type="email"
                    required
                    autoComplete="email"
                    autoFocus
                    placeholder="you@example.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="h-10 w-full rounded-md border border-input bg-background pl-10 pr-4 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none focus:ring-1 focus:ring-primary"
                    disabled={isSubmitting}
                    aria-describedby="email-help"
                  />
                </div>
                <p id="email-help" className="text-xs text-muted-foreground">
                  You must be on the invite list to sign in.
                </p>
              </div>

              <Button
                type="submit"
                className="w-full"
                disabled={isSubmitting || !email.trim()}
              >
                {isSubmitting ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Sending...
                  </>
                ) : (
                  "Send Magic Link"
                )}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>

      <p className="text-center text-xs text-muted-foreground">
        Powered by quantitative analysis and machine learning
      </p>
    </div>
  );
}
