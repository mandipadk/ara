-- Ara Supabase Schema — Auth, Signals, Realtime & Operational Data
-- Run this in Supabase SQL Editor or via migration tool
--
-- This creates all tables needed for:
-- - Signals (Realtime-enabled)
-- - Bot status (Realtime-enabled)
-- - Analysis snapshots (Realtime-enabled)
-- - Error tracking (replaces Sentry)
-- - App logs

-- ============================================
-- Signals — Actionable buy/sell recommendations
-- Realtime-enabled: dashboard subscribes to INSERT events
-- ============================================
CREATE TABLE IF NOT EXISTS signals (
  id SERIAL PRIMARY KEY,
  ticker TEXT NOT NULL,
  ts TIMESTAMPTZ NOT NULL,
  signal TEXT NOT NULL CHECK (signal IN ('buy', 'sell')),
  composite_score REAL,
  confidence REAL CHECK (confidence >= 0 AND confidence <= 1),
  factors JSONB DEFAULT '{}',
  sector TEXT,
  emailed BOOLEAN DEFAULT FALSE,
  created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_signals_ticker ON signals(ticker);
CREATE INDEX idx_signals_ts ON signals(ts DESC);
CREATE INDEX idx_signals_signal ON signals(signal, ts DESC);
CREATE INDEX idx_signals_created ON signals(created_at DESC);

-- ============================================
-- Bot Status — Singleton row for heartbeat monitoring
-- Realtime-enabled: dashboard subscribes to UPDATE events
-- ============================================
CREATE TABLE IF NOT EXISTS bot_status (
  id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),  -- Enforce singleton
  last_poll_at TIMESTAMPTZ,
  last_poll_duration_ms INTEGER,
  polling_active BOOLEAN DEFAULT FALSE,
  model_version TEXT DEFAULT 'none',
  signals_today INTEGER DEFAULT 0,
  errors_today INTEGER DEFAULT 0,
  restart_count INTEGER DEFAULT 0,
  market_regime TEXT DEFAULT 'unknown' CHECK (market_regime IN ('bull', 'bear', 'sideways', 'unknown')),
  data_source TEXT DEFAULT 'none' CHECK (data_source IN ('alpaca', 'yfinance', 'none')),
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Insert the singleton row
INSERT INTO bot_status (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- ============================================
-- Analysis Snapshots — Latest scores for all stocks
-- Realtime-enabled: dashboard subscribes for live grid updates
-- Upserted every 5-minute cycle by the backend
-- ============================================
CREATE TABLE IF NOT EXISTS analysis_snapshots (
  ticker TEXT PRIMARY KEY,
  composite_score REAL DEFAULT 0,
  confidence REAL DEFAULT 0,
  signal TEXT DEFAULT 'hold' CHECK (signal IN ('buy', 'sell', 'hold')),
  trend_z REAL DEFAULT 0,
  momentum_z REAL DEFAULT 0,
  volume_z REAL DEFAULT 0,
  volatility_z REAL DEFAULT 0,
  contract_z REAL DEFAULT 0,
  ml_z REAL DEFAULT 0,
  price REAL,
  change_pct REAL,
  sector TEXT,
  updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_snapshots_signal ON analysis_snapshots(signal);
CREATE INDEX idx_snapshots_score ON analysis_snapshots(composite_score DESC);

-- ============================================
-- Error Tracking — Replaces Sentry
-- ============================================

-- Error Groups: Deduplicated by fingerprint
CREATE TABLE IF NOT EXISTS error_groups (
  id SERIAL PRIMARY KEY,
  fingerprint VARCHAR(64) UNIQUE NOT NULL,
  error_type VARCHAR(255),
  error_message TEXT,
  first_seen_at TIMESTAMPTZ DEFAULT NOW(),
  last_seen_at TIMESTAMPTZ DEFAULT NOW(),
  occurrence_count INTEGER DEFAULT 1,
  status VARCHAR(20) DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'ignored')),
  severity VARCHAR(20) DEFAULT 'error' CHECK (severity IN ('critical', 'error', 'warning')),
  last_alerted_at TIMESTAMPTZ
);

CREATE INDEX idx_error_groups_status ON error_groups(status);
CREATE INDEX idx_error_groups_severity ON error_groups(severity);
CREATE INDEX idx_error_groups_last_seen ON error_groups(last_seen_at DESC);

-- Error Events: Individual occurrences with full context
CREATE TABLE IF NOT EXISTS error_events (
  id SERIAL PRIMARY KEY,
  group_id INTEGER REFERENCES error_groups(id) ON DELETE CASCADE,
  timestamp TIMESTAMPTZ DEFAULT NOW(),
  traceback TEXT,
  context JSONB DEFAULT '{}',
  request_id VARCHAR(36)
);

CREATE INDEX idx_error_events_group ON error_events(group_id);
CREATE INDEX idx_error_events_ts ON error_events(timestamp DESC);

-- ============================================
-- App Logs — Persistent WARNING+ and trading events
-- ============================================
CREATE TABLE IF NOT EXISTS app_logs (
  id SERIAL PRIMARY KEY,
  timestamp TIMESTAMPTZ DEFAULT NOW(),
  level VARCHAR(10) NOT NULL CHECK (level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL')),
  event_type VARCHAR(50),
  message TEXT,
  context JSONB DEFAULT '{}'
);

CREATE INDEX idx_app_logs_level ON app_logs(level);
CREATE INDEX idx_app_logs_event_type ON app_logs(event_type);
CREATE INDEX idx_app_logs_ts ON app_logs(timestamp DESC);

-- ============================================
-- Enable Supabase Realtime on key tables
-- ============================================
ALTER PUBLICATION supabase_realtime ADD TABLE signals;
ALTER PUBLICATION supabase_realtime ADD TABLE bot_status;
ALTER PUBLICATION supabase_realtime ADD TABLE analysis_snapshots;

-- ============================================
-- Row Level Security (RLS)
-- ============================================

-- Enable RLS on all tables
ALTER TABLE signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE bot_status ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE error_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE error_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE app_logs ENABLE ROW LEVEL SECURITY;

-- Service role can do everything (backend writes)
-- These policies allow the service_role key to bypass RLS
CREATE POLICY "Service role full access on signals"
  ON signals FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "Service role full access on bot_status"
  ON bot_status FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "Service role full access on analysis_snapshots"
  ON analysis_snapshots FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "Service role full access on error_groups"
  ON error_groups FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "Service role full access on error_events"
  ON error_events FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

CREATE POLICY "Service role full access on app_logs"
  ON app_logs FOR ALL
  USING (auth.role() = 'service_role')
  WITH CHECK (auth.role() = 'service_role');

-- Authenticated users can read (for the dashboard)
CREATE POLICY "Authenticated users can read signals"
  ON signals FOR SELECT
  USING (auth.role() = 'authenticated');

CREATE POLICY "Authenticated users can read bot_status"
  ON bot_status FOR SELECT
  USING (auth.role() = 'authenticated');

CREATE POLICY "Authenticated users can read analysis_snapshots"
  ON analysis_snapshots FOR SELECT
  USING (auth.role() = 'authenticated');

CREATE POLICY "Authenticated users can read error_groups"
  ON error_groups FOR SELECT
  USING (auth.role() = 'authenticated');

CREATE POLICY "Authenticated users can read error_events"
  ON error_events FOR SELECT
  USING (auth.role() = 'authenticated');

CREATE POLICY "Authenticated users can read app_logs"
  ON app_logs FOR SELECT
  USING (auth.role() = 'authenticated');

-- Anon users can also read via Realtime (for WebSocket subscriptions with anon key)
CREATE POLICY "Anon can read signals for realtime"
  ON signals FOR SELECT
  USING (auth.role() = 'anon');

CREATE POLICY "Anon can read bot_status for realtime"
  ON bot_status FOR SELECT
  USING (auth.role() = 'anon');

CREATE POLICY "Anon can read analysis_snapshots for realtime"
  ON analysis_snapshots FOR SELECT
  USING (auth.role() = 'anon');
