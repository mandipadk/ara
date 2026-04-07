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

export interface ContractAlertProps {
  ticker: string;
  companyName: string;
  contractAmount: number;
  agency: string;
  description: string;
  contractScore: number;
  impactEstimate: string;
  awardDate: string;
  dashboardUrl?: string;
  generatedAt: string;
}

/* ------------------------------------------------------------------ */
/*  Subject helper                                                     */
/* ------------------------------------------------------------------ */

export function subject(
  props: Pick<ContractAlertProps, "ticker" | "companyName" | "contractAmount">
) {
  const amt = formatCurrency(props.contractAmount);
  return `\u{1F4DC} ${props.ticker} — ${amt} Contract Award`;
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
  blue: "#3b82f6",
  blueBg: "#0a1a2d",
  blueBorder: "#1d3f7c",
  amber: "#f59e0b",
  amberBg: "#2d2106",
  amberBorder: "#7c5e1d",
  purple: "#a855f7",
  purpleBg: "#1a0a2d",
  purpleBorder: "#5b217c",
};

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

function formatCurrency(n: number): string {
  if (n >= 1_000_000_000) {
    return `$${(n / 1_000_000_000).toFixed(1)}B`;
  }
  if (n >= 1_000_000) {
    return `$${(n / 1_000_000).toFixed(1)}M`;
  }
  if (n >= 1_000) {
    return `$${(n / 1_000).toFixed(0)}K`;
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 0,
  }).format(n);
}

function formatCurrencyFull(n: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(n);
}

function scoreColor(score: number): string {
  if (score >= 7) return colors.green;
  if (score >= 4) return colors.amber;
  return "#ef4444";
}

function impactLabel(score: number): string {
  if (score >= 8) return "Very High";
  if (score >= 6) return "High";
  if (score >= 4) return "Moderate";
  if (score >= 2) return "Low";
  return "Minimal";
}

/* ------------------------------------------------------------------ */
/*  Component                                                          */
/* ------------------------------------------------------------------ */

export const ContractAlert = ({
  ticker = "RTX",
  companyName = "RTX Corporation",
  contractAmount = 2_450_000_000,
  agency = "Department of Defense",
  description = "Production and delivery of next-generation Patriot missile defense system components under a multi-year procurement contract supporting allied nations.",
  contractScore = 8.4,
  impactEstimate = "Represents ~3.2% of annual revenue. Expected to contribute $0.12 EPS annually over 5-year contract period.",
  awardDate = "2026-04-05",
  dashboardUrl = "https://ara.mokalabs.com/dashboard",
  generatedAt = "2026-04-06T14:30:00Z",
}: ContractAlertProps) => {
  const previewText = `${ticker} awarded ${formatCurrency(contractAmount)} contract by ${agency} — Impact score ${contractScore}/10`;

  // Score bar segments (10 segments)
  const filledSegments = Math.round(contractScore);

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
              ARA CONTRACT INTELLIGENCE
            </Text>
          </Section>

          {/* Main card */}
          <Section
            style={{
              backgroundColor: colors.card,
              border: `1px solid ${colors.border}`,
              borderRadius: "12px",
              overflow: "hidden",
              marginBottom: "16px",
            }}
          >
            {/* Top accent bar */}
            <Section
              style={{
                backgroundColor: colors.purple,
                height: "4px",
              }}
            />

            {/* Contract amount hero */}
            <Section style={{ padding: "28px 24px 8px", textAlign: "center" as const }}>
              <Text
                style={{
                  fontSize: "11px",
                  color: colors.textMuted,
                  textTransform: "uppercase" as const,
                  letterSpacing: "2px",
                  margin: "0 0 8px",
                }}
              >
                Contract Awarded
              </Text>
              <Heading
                as="h1"
                style={{
                  fontFamily: mono,
                  fontSize: "44px",
                  fontWeight: 700,
                  color: colors.green,
                  margin: "0 0 4px",
                  letterSpacing: "-1px",
                }}
              >
                {formatCurrency(contractAmount)}
              </Heading>
              <Text
                style={{
                  fontSize: "13px",
                  color: colors.textMuted,
                  fontFamily: mono,
                  margin: "0 0 20px",
                }}
              >
                {formatCurrencyFull(contractAmount)}
              </Text>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Company + Ticker */}
            <Section style={{ padding: "20px 24px" }}>
              <Row>
                <Column style={{ verticalAlign: "middle" }}>
                  <Text
                    style={{
                      fontSize: "22px",
                      fontWeight: 700,
                      color: colors.textPrimary,
                      margin: "0 0 2px",
                    }}
                  >
                    {companyName}
                  </Text>
                  <Text
                    style={{
                      fontSize: "15px",
                      fontFamily: mono,
                      color: colors.textSecondary,
                      margin: "0",
                    }}
                  >
                    {ticker}
                  </Text>
                </Column>
                <Column style={{ width: "auto", textAlign: "right" as const, verticalAlign: "middle" }}>
                  {/* Agency badge */}
                  <Text
                    style={{
                      display: "inline-block",
                      backgroundColor: colors.blueBg,
                      border: `1px solid ${colors.blueBorder}`,
                      color: colors.blue,
                      fontSize: "12px",
                      fontWeight: 600,
                      padding: "6px 14px",
                      borderRadius: "6px",
                      margin: "0",
                    }}
                  >
                    {agency}
                  </Text>
                </Column>
              </Row>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Contract description */}
            <Section style={{ padding: "20px 24px" }}>
              <Text
                style={{
                  fontSize: "11px",
                  color: colors.textMuted,
                  textTransform: "uppercase" as const,
                  letterSpacing: "1.5px",
                  fontWeight: 600,
                  margin: "0 0 8px",
                }}
              >
                Contract Description
              </Text>
              <Text
                style={{
                  fontSize: "14px",
                  color: colors.textSecondary,
                  lineHeight: "22px",
                  margin: "0",
                }}
              >
                {description}
              </Text>
            </Section>
          </Section>

          {/* Impact assessment card */}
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
                Impact Assessment
              </Text>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Contract score */}
            <Section style={{ padding: "20px 24px" }}>
              <Row>
                <Column style={{ width: "50%", verticalAlign: "top" }}>
                  <Text
                    style={{
                      fontSize: "11px",
                      color: colors.textMuted,
                      textTransform: "uppercase" as const,
                      letterSpacing: "1px",
                      margin: "0 0 8px",
                    }}
                  >
                    Contract Score
                  </Text>
                  <Text
                    style={{
                      fontSize: "36px",
                      fontWeight: 700,
                      fontFamily: mono,
                      color: scoreColor(contractScore),
                      margin: "0 0 4px",
                    }}
                  >
                    {contractScore.toFixed(1)}
                    <span
                      style={{
                        fontSize: "16px",
                        color: colors.textMuted,
                        fontWeight: 400,
                      }}
                    >
                      /10
                    </span>
                  </Text>
                  <Text
                    style={{
                      fontSize: "13px",
                      color: scoreColor(contractScore),
                      fontWeight: 600,
                      margin: "0",
                    }}
                  >
                    {impactLabel(contractScore)} Impact
                  </Text>
                </Column>
                <Column style={{ width: "50%", verticalAlign: "top" }}>
                  {/* Score visualization as bar segments */}
                  <Text
                    style={{
                      fontSize: "11px",
                      color: colors.textMuted,
                      textTransform: "uppercase" as const,
                      letterSpacing: "1px",
                      margin: "0 0 12px",
                    }}
                  >
                    Score Breakdown
                  </Text>
                  <Section>
                    <Row>
                      {Array.from({ length: 10 }, (_, i) => (
                        <Column key={i} style={{ width: "10%", padding: "0 1px" }}>
                          <Section
                            style={{
                              height: "24px",
                              borderRadius: "3px",
                              backgroundColor:
                                i < filledSegments
                                  ? scoreColor(contractScore)
                                  : "#1e1e1e",
                              opacity: i < filledSegments ? 1 : 0.4,
                            }}
                          />
                        </Column>
                      ))}
                    </Row>
                  </Section>
                </Column>
              </Row>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Impact estimate */}
            <Section style={{ padding: "20px 24px" }}>
              <Text
                style={{
                  fontSize: "11px",
                  color: colors.textMuted,
                  textTransform: "uppercase" as const,
                  letterSpacing: "1.5px",
                  fontWeight: 600,
                  margin: "0 0 8px",
                }}
              >
                Financial Impact
              </Text>
              <Text
                style={{
                  fontSize: "14px",
                  color: colors.textSecondary,
                  lineHeight: "22px",
                  margin: "0",
                }}
              >
                {impactEstimate}
              </Text>
            </Section>

            <Hr style={{ borderColor: colors.border, margin: "0" }} />

            {/* Award date */}
            <Section style={{ padding: "16px 24px" }}>
              <Row>
                <Column style={{ width: "50%" }}>
                  <Text
                    style={{
                      fontSize: "12px",
                      color: colors.textMuted,
                      margin: "0",
                    }}
                  >
                    Award Date
                  </Text>
                </Column>
                <Column style={{ width: "50%", textAlign: "right" as const }}>
                  <Text
                    style={{
                      fontSize: "14px",
                      fontFamily: mono,
                      color: colors.textPrimary,
                      margin: "0",
                    }}
                  >
                    {new Date(awardDate).toLocaleDateString("en-US", {
                      year: "numeric",
                      month: "long",
                      day: "numeric",
                    })}
                  </Text>
                </Column>
              </Row>
            </Section>
          </Section>

          {/* CTA Button */}
          {dashboardUrl && (
            <Section style={{ textAlign: "center" as const, padding: "8px 0 16px" }}>
              <Button
                href={dashboardUrl}
                style={{
                  backgroundColor: colors.purple,
                  color: "#ffffff",
                  fontFamily,
                  fontSize: "15px",
                  fontWeight: 700,
                  textDecoration: "none",
                  padding: "14px 32px",
                  borderRadius: "8px",
                  display: "inline-block",
                }}
              >
                View Contract Details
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
              Generated{" "}
              {new Date(generatedAt).toLocaleString("en-US", {
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </Text>
            <Text
              style={{
                fontSize: "11px",
                color: colors.textMuted,
                margin: "0 0 4px",
                lineHeight: "16px",
              }}
            >
              Contract data sourced from USAspending.gov and FPDS. Not financial advice.
            </Text>
            <Link
              href={`${dashboardUrl || "#"}/settings/notifications`}
              style={{
                fontSize: "11px",
                color: colors.textMuted,
                textDecoration: "underline",
              }}
            >
              Unsubscribe from contract alerts
            </Link>
          </Section>
        </Container>
      </Body>
    </Html>
  );
};

export default ContractAlert;
