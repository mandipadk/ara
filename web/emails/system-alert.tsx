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

export interface SystemAlertProps {
  title: string;
  severity: "critical" | "error" | "warning" | "info";
  message: string;
  details?: Record<string, string | number>;
  timestamp: string;
  dashboardUrl?: string;
}

/* ------------------------------------------------------------------ */
/*  Subject helper                                                     */
/* ------------------------------------------------------------------ */

export function subject(props: Pick<SystemAlertProps, "title" | "severity">) {
  const icons: Record<SystemAlertProps["severity"], string> = {
    critical: "\u{1F6A8}",
    error: "\u{274C}",
    warning: "\u{26A0}\u{FE0F}",
    info: "\u{2139}\u{FE0F}",
  };
  return `${icons[props.severity]} [${props.severity.toUpperCase()}] ${props.title}`;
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
  textPrimary: "#e5e5e5",
  textSecondary: "#a0a0a0",
  textMuted: "#666666",
};

const severityConfig: Record<
  SystemAlertProps["severity"],
  { color: string; bg: string; border: string; label: string; icon: string }
> = {
  critical: {
    color: "#ef4444",
    bg: "#2d0a0a",
    border: "#7f1d1d",
    label: "CRITICAL",
    icon: "\u{1F534}",
  },
  error: {
    color: "#f97316",
    bg: "#2d1a0a",
    border: "#7c4a1d",
    label: "ERROR",
    icon: "\u{1F7E0}",
  },
  warning: {
    color: "#eab308",
    bg: "#2d2a0a",
    border: "#7c6e1d",
    label: "WARNING",
    icon: "\u{1F7E1}",
  },
  info: {
    color: "#3b82f6",
    bg: "#0a1a2d",
    border: "#1d3f7c",
    label: "INFO",
    icon: "\u{1F535}",
  },
};

/* ------------------------------------------------------------------ */
/*  Component                                                          */
/* ------------------------------------------------------------------ */

export const SystemAlert = ({
  title = "Pipeline Stall Detected",
  severity = "critical",
  message = "The market-data ingestion pipeline has not processed any records in the last 15 minutes. Last successful batch completed at 14:15 UTC.",
  details = {
    Pipeline: "market-data-ingest",
    "Last Batch": "2026-04-06T14:15:00Z",
    "Records Pending": 48312,
    Host: "worker-03.ara.internal",
    "Uptime (hrs)": 127.4,
  },
  timestamp = "2026-04-06T14:30:00Z",
  dashboardUrl = "https://ara.mokalabs.com/dashboard",
}: SystemAlertProps) => {
  const sev = severityConfig[severity];
  const detailEntries = details ? Object.entries(details) : [];

  const previewText = `[${sev.label}] ${title} — ${message.slice(0, 100)}`;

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
              ARA SYSTEM ALERT
            </Text>
          </Section>

          {/* Severity banner */}
          <Section
            style={{
              backgroundColor: sev.bg,
              border: `1px solid ${sev.border}`,
              borderRadius: "12px",
              overflow: "hidden",
              marginBottom: "16px",
            }}
          >
            {/* Severity indicator bar */}
            <Section
              style={{
                backgroundColor: sev.color,
                height: "4px",
              }}
            />

            <Section style={{ padding: "24px 24px 20px" }}>
              {/* Severity badge */}
              <Text
                style={{
                  display: "inline-block",
                  backgroundColor: sev.bg,
                  border: `1px solid ${sev.border}`,
                  color: sev.color,
                  fontSize: "12px",
                  fontWeight: 700,
                  letterSpacing: "2px",
                  padding: "4px 14px",
                  borderRadius: "4px",
                  textTransform: "uppercase" as const,
                  margin: "0 0 16px",
                }}
              >
                {sev.icon} {sev.label}
              </Text>

              {/* Title */}
              <Heading
                as="h1"
                style={{
                  fontSize: "24px",
                  fontWeight: 700,
                  color: colors.textPrimary,
                  margin: "0 0 12px",
                  lineHeight: "32px",
                }}
              >
                {title}
              </Heading>

              {/* Message */}
              <Text
                style={{
                  fontSize: "15px",
                  color: colors.textSecondary,
                  lineHeight: "24px",
                  margin: "0",
                }}
              >
                {message}
              </Text>
            </Section>
          </Section>

          {/* Details table */}
          {detailEntries.length > 0 && (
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
                  Details
                </Text>
              </Section>

              <Hr style={{ borderColor: colors.border, margin: "0" }} />

              <Section style={{ padding: "4px 24px 12px" }}>
                {detailEntries.map(([key, value], index) => (
                  <Row
                    key={key}
                    style={{
                      borderBottom:
                        index < detailEntries.length - 1
                          ? `1px solid ${colors.border}`
                          : "none",
                      padding: "10px 0",
                    }}
                  >
                    <Column style={{ width: "40%", verticalAlign: "top" }}>
                      <Text
                        style={{
                          margin: "0",
                          fontSize: "13px",
                          color: colors.textMuted,
                        }}
                      >
                        {key}
                      </Text>
                    </Column>
                    <Column style={{ width: "60%", verticalAlign: "top" }}>
                      <Text
                        style={{
                          margin: "0",
                          fontSize: "14px",
                          fontFamily: mono,
                          color: colors.textPrimary,
                        }}
                      >
                        {String(value)}
                      </Text>
                    </Column>
                  </Row>
                ))}
              </Section>
            </Section>
          )}

          {/* CTA Button */}
          {dashboardUrl && (
            <Section style={{ textAlign: "center" as const, padding: "8px 0 16px" }}>
              <Button
                href={dashboardUrl}
                style={{
                  backgroundColor: sev.color,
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
                View Dashboard
              </Button>
            </Section>
          )}

          {/* Timestamp */}
          <Hr style={{ borderColor: colors.border, margin: "24px 0 16px" }} />
          <Section style={{ textAlign: "center" as const }}>
            <Text
              style={{
                fontSize: "12px",
                color: colors.textMuted,
                margin: "0 0 4px",
                lineHeight: "18px",
                fontFamily: mono,
              }}
            >
              {new Date(timestamp).toLocaleString("en-US", {
                dateStyle: "medium",
                timeStyle: "long",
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
              Automated system alert from Ara
            </Text>
            <Link
              href={`${dashboardUrl || "#"}/settings/notifications`}
              style={{
                fontSize: "11px",
                color: colors.textMuted,
                textDecoration: "underline",
              }}
            >
              Manage notification preferences
            </Link>
          </Section>
        </Container>
      </Body>
    </Html>
  );
};

export default SystemAlert;
