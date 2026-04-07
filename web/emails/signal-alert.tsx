import {
  Body,
  Button,
  Container,
  Head,
  Heading,
  Hr,
  Html,
  Link,
  Preview,
  Section,
  Text,
  Row,
  Column,
} from "@react-email/components";
import * as React from "react";

/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

interface Factor {
  value: number;
  label: string;
}

export interface SignalAlertProps {
  ticker: string;
  signal: "buy" | "sell";
  compositeScore: number;
  confidence: number;
  price: number;
  sector: string;
  regime: string;
  factors: {
    trend?: Factor;
    momentum?: Factor;
    volume?: Factor;
    volatility?: Factor;
    contract?: Factor;
    ml?: Factor;
    top_factor?: string;
  };
  dashboardUrl?: string;
  generatedAt: string;
}

/* ------------------------------------------------------------------ */
/*  Subject helper                                                     */
/* ------------------------------------------------------------------ */

export function subject(props: Pick<SignalAlertProps, "ticker" | "signal" | "compositeScore">) {
  const arrow = props.signal === "buy" ? "▲" : "▼";
  return `${arrow} ${props.signal.toUpperCase()} ${props.ticker} — Score ${props.compositeScore.toFixed(1)}`;
}

/* ------------------------------------------------------------------ */
/*  Style constants                                                    */
/* ------------------------------------------------------------------ */

const fontFamily =
  '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
const mono = '"SF Mono", "Fira Code", "Fira Mono", "Roboto Mono", Menlo, Courier, monospace';

const colors = {
  bg: "#0a0a0a",
  card: "#111111",
  border: "#1e1e1e",
  borderAccent: "#2a2a2a",
  textPrimary: "#e5e5e5",
  textSecondary: "#a0a0a0",
  textMuted: "#666666",
  green: "#22c55e",
  greenBg: "#052e16",
  greenBorder: "#166534",
  red: "#ef4444",
  redBg: "#2d0a0a",
  redBorder: "#7f1d1d",
  blue: "#3b82f6",
  yellow: "#eab308",
};

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function scoreColor(score: number): string {
  if (score >= 1.5) return colors.green;
  if (score >= 0.5) return "#4ade80";
  if (score > -0.5) return colors.yellow;
  if (score > -1.5) return "#fb923c";
  return colors.red;
}

function formatPrice(n: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
  }).format(n);
}

function formatPercent(n: number): string {
  return `${Math.round(n)}%`;
}

function formatScore(n: number): string {
  const sign = n >= 0 ? "+" : "";
  return `${sign}${n.toFixed(2)}`;
}

/* ------------------------------------------------------------------ */
/*  Component                                                          */
/* ------------------------------------------------------------------ */

export const SignalAlert = ({
  ticker = "LMT",
  signal = "buy",
  compositeScore = 2.14,
  confidence = 87,
  price = 478.32,
  sector = "Defense",
  regime = "Bullish",
  factors = {
    trend: { value: 1.82, label: "Strong uptrend" },
    momentum: { value: 1.45, label: "Accelerating" },
    volume: { value: 0.92, label: "Above average" },
    volatility: { value: -0.34, label: "Normal range" },
    contract: { value: 2.61, label: "Major award" },
    ml: { value: 1.12, label: "Bullish signal" },
    top_factor: "contract",
  },
  dashboardUrl = "https://ara.mokalabs.com/dashboard",
  generatedAt = "2026-04-06T14:30:00Z",
}: SignalAlertProps) => {
  const isBuy = signal === "buy";
  const signalColor = isBuy ? colors.green : colors.red;
  const signalBg = isBuy ? colors.greenBg : colors.redBg;
  const signalBorder = isBuy ? colors.greenBorder : colors.redBorder;

  const factorEntries: Array<{ key: string; name: string; factor?: Factor }> = [
    { key: "trend", name: "Trend", factor: factors.trend },
    { key: "momentum", name: "Momentum", factor: factors.momentum },
    { key: "volume", name: "Volume", factor: factors.volume },
    { key: "volatility", name: "Volatility", factor: factors.volatility },
    { key: "contract", name: "Contract", factor: factors.contract },
    { key: "ml", name: "ML Model", factor: factors.ml },
  ].filter((e) => e.factor != null);

  const previewText = `${signal.toUpperCase()} ${ticker} — Composite ${compositeScore.toFixed(1)} (${formatPercent(confidence)} confidence) at ${formatPrice(price)}`;

  return (
    <Html>
      <Head />
      <Preview>{previewText}</Preview>
      <Body style={{ backgroundColor: colors.bg, fontFamily, margin: 0, padding: 0 }}>
        <Container
          style={{
            maxWidth: "600px",
            margin: "0 auto",
            padding: "20px 16px",
          }}
        >
          {/* Header */}
          <Section style={{ textAlign: "center" as const, padding: "16px 0 8px" }}>
            <Text
              style={{
                fontSize: "13px",
                color: colors.textMuted,
                letterSpacing: "2px",
                textTransform: "uppercase" as const,
                margin: "0 0 4px",
              }}
            >
              ARA TRADING SYSTEM
            </Text>
          </Section>

          {/* Signal card */}
          <Section
            style={{
              backgroundColor: colors.card,
              border: `1px solid ${colors.border}`,
              borderRadius: "12px",
              overflow: "hidden",
              marginBottom: "16px",
            }}
          >
            {/* Signal badge + ticker */}
            <Section style={{ padding: "24px 24px 16px", textAlign: "center" as const }}>
              {/* Signal badge */}
              <Text
                style={{
                  display: "inline-block",
                  backgroundColor: signalBg,
                  border: `1px solid ${signalBorder}`,
                  color: signalColor,
                  fontSize: "14px",
                  fontWeight: 700,
                  letterSpacing: "3px",
                  padding: "6px 24px",
                  borderRadius: "6px",
                  textTransform: "uppercase" as const,
                  margin: "0 0 16px",
                }}
              >
                {isBuy ? "▲ BUY" : "▼ SELL"}
              </Text>

              {/* Ticker */}
              <Heading
                as="h1"
                style={{
                  fontFamily: mono,
                  fontSize: "48px",
                  fontWeight: 700,
                  color: colors.textPrimary,
                  margin: "0 0 4px",
                  letterSpacing: "2px",
                }}
              >
                {ticker}
              </Heading>

              {/* Sector + Regime */}
              <Text
                style={{
                  fontSize: "14px",
                  color: colors.textSecondary,
                  margin: "0",
                }}
              >
                {sector} &middot; {regime} Regime
              </Text>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Score + Confidence + Price row */}
            <Section style={{ padding: "20px 24px" }}>
              <Row>
                <Column style={{ width: "33%", textAlign: "center" as const }}>
                  <Text
                    style={{
                      fontSize: "11px",
                      color: colors.textMuted,
                      textTransform: "uppercase" as const,
                      letterSpacing: "1px",
                      margin: "0 0 6px",
                    }}
                  >
                    Composite Score
                  </Text>
                  <Text
                    style={{
                      fontSize: "28px",
                      fontWeight: 700,
                      fontFamily: mono,
                      color: scoreColor(compositeScore),
                      margin: "0",
                    }}
                  >
                    {formatScore(compositeScore)}
                  </Text>
                </Column>
                <Column style={{ width: "34%", textAlign: "center" as const }}>
                  <Text
                    style={{
                      fontSize: "11px",
                      color: colors.textMuted,
                      textTransform: "uppercase" as const,
                      letterSpacing: "1px",
                      margin: "0 0 6px",
                    }}
                  >
                    Confidence
                  </Text>
                  <Text
                    style={{
                      fontSize: "28px",
                      fontWeight: 700,
                      fontFamily: mono,
                      color: colors.textPrimary,
                      margin: "0 0 8px",
                    }}
                  >
                    {formatPercent(confidence)}
                  </Text>
                  {/* Confidence bar */}
                  <Section
                    style={{
                      backgroundColor: "#1e1e1e",
                      borderRadius: "4px",
                      height: "6px",
                      maxWidth: "100px",
                      margin: "0 auto",
                      overflow: "hidden",
                    }}
                  >
                    <Section
                      style={{
                        backgroundColor: signalColor,
                        height: "6px",
                        width: `${Math.min(100, Math.max(0, confidence))}%`,
                        borderRadius: "4px",
                      }}
                    />
                  </Section>
                </Column>
                <Column style={{ width: "33%", textAlign: "center" as const }}>
                  <Text
                    style={{
                      fontSize: "11px",
                      color: colors.textMuted,
                      textTransform: "uppercase" as const,
                      letterSpacing: "1px",
                      margin: "0 0 6px",
                    }}
                  >
                    Price
                  </Text>
                  <Text
                    style={{
                      fontSize: "28px",
                      fontWeight: 700,
                      fontFamily: mono,
                      color: colors.textPrimary,
                      margin: "0",
                    }}
                  >
                    {formatPrice(price)}
                  </Text>
                </Column>
              </Row>
            </Section>
          </Section>

          {/* Factor breakdown */}
          <Section
            style={{
              backgroundColor: colors.card,
              border: `1px solid ${colors.border}`,
              borderRadius: "12px",
              overflow: "hidden",
              marginBottom: "16px",
            }}
          >
            <Section style={{ padding: "16px 24px 8px" }}>
              <Text
                style={{
                  fontSize: "13px",
                  color: colors.textMuted,
                  textTransform: "uppercase" as const,
                  letterSpacing: "1.5px",
                  fontWeight: 600,
                  margin: "0",
                }}
              >
                Factor Breakdown
              </Text>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Factor rows */}
            <Section style={{ padding: "4px 24px 16px" }}>
              {factorEntries.map(({ key, name, factor }) => {
                const isTopFactor = factors.top_factor === key;
                const val = factor!.value;
                const isPositive = val >= 0;

                return (
                  <Row
                    key={key}
                    style={{
                      borderBottom: `1px solid ${colors.border}`,
                      padding: "10px 0",
                    }}
                  >
                    <Column style={{ width: "24px", verticalAlign: "middle" }}>
                      <Text style={{ margin: "0", fontSize: "14px" }}>
                        {isPositive ? (
                          <span style={{ color: colors.green }}>&#10003;</span>
                        ) : (
                          <span style={{ color: colors.red }}>&#9888;</span>
                        )}
                      </Text>
                    </Column>
                    <Column style={{ verticalAlign: "middle" }}>
                      <Text
                        style={{
                          margin: "0",
                          fontSize: "14px",
                          color: colors.textPrimary,
                          fontWeight: isTopFactor ? 700 : 400,
                        }}
                      >
                        {name}
                        {isTopFactor && (
                          <span
                            style={{
                              fontSize: "10px",
                              color: signalColor,
                              marginLeft: "8px",
                              textTransform: "uppercase" as const,
                              letterSpacing: "1px",
                              fontWeight: 600,
                            }}
                          >
                            TOP FACTOR
                          </span>
                        )}
                      </Text>
                      <Text
                        style={{
                          margin: "2px 0 0",
                          fontSize: "12px",
                          color: colors.textMuted,
                        }}
                      >
                        {factor!.label}
                      </Text>
                    </Column>
                    <Column style={{ width: "72px", textAlign: "right" as const, verticalAlign: "middle" }}>
                      <Text
                        style={{
                          margin: "0",
                          fontSize: "15px",
                          fontFamily: mono,
                          fontWeight: 600,
                          color: scoreColor(val),
                        }}
                      >
                        {formatScore(val)}
                      </Text>
                    </Column>
                  </Row>
                );
              })}
            </Section>
          </Section>

          {/* CTA Button */}
          {dashboardUrl && (
            <Section style={{ textAlign: "center" as const, padding: "8px 0 16px" }}>
              <Button
                href={dashboardUrl}
                style={{
                  backgroundColor: signalColor,
                  color: "#000000",
                  fontFamily,
                  fontSize: "15px",
                  fontWeight: 700,
                  textDecoration: "none",
                  padding: "14px 32px",
                  borderRadius: "8px",
                  display: "inline-block",
                }}
              >
                View Full Analysis
              </Button>
            </Section>
          )}

          {/* Footer */}
          <Hr style={{ borderColor: colors.border, margin: "24px 0 16px" }} />
          <Section style={{ textAlign: "center" as const }}>
            <Text
              style={{
                fontSize: "12px",
                color: colors.textMuted,
                margin: "0 0 4px",
                lineHeight: "18px",
              }}
            >
              Generated {new Date(generatedAt).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}
            </Text>
            <Text
              style={{
                fontSize: "11px",
                color: colors.textMuted,
                margin: "0 0 4px",
                lineHeight: "16px",
              }}
            >
              This is an automated alert from Ara. Not financial advice.
            </Text>
            <Link
              href={`${dashboardUrl || "#"}/settings/notifications`}
              style={{
                fontSize: "11px",
                color: colors.textMuted,
                textDecoration: "underline",
              }}
            >
              Unsubscribe from signal alerts
            </Link>
          </Section>
        </Container>
      </Body>
    </Html>
  );
};

export default SignalAlert;
