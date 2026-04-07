-- Ara D1 Schema — Time-Series & Analysis Data
-- Run this via: wrangler d1 execute ara-db --file=./schema.sql

-- Raw 5-minute OHLCV bars from market data providers
CREATE TABLE IF NOT EXISTS stock_bars (
  ticker TEXT NOT NULL,
  ts INTEGER NOT NULL,           -- Unix timestamp (seconds)
  open REAL NOT NULL,
  high REAL NOT NULL,
  low REAL NOT NULL,
  close REAL NOT NULL,
  volume INTEGER NOT NULL,
  vwap REAL,
  PRIMARY KEY (ticker, ts)
);

-- Index for time-range queries per ticker
CREATE INDEX IF NOT EXISTS idx_stock_bars_ts ON stock_bars(ts);

-- Index for getting latest bars across all tickers
CREATE INDEX IF NOT EXISTS idx_stock_bars_ticker_ts ON stock_bars(ticker, ts DESC);

-- Computed analysis results per 5-minute cycle
CREATE TABLE IF NOT EXISTS analysis_results (
  ticker TEXT NOT NULL,
  ts INTEGER NOT NULL,           -- Unix timestamp of the analysis cycle
  -- Trend indicators
  ema_9 REAL,
  ema_21 REAL,
  ema_50 REAL,
  ema_200 REAL,
  adx REAL,
  -- Momentum indicators
  rsi REAL,
  macd REAL,
  macd_signal REAL,
  macd_hist REAL,
  -- Volume indicators
  obv REAL,
  mfi REAL,
  -- Volatility indicators
  bb_upper REAL,
  bb_lower REAL,
  bb_width REAL,
  atr REAL,
  keltner_upper REAL,
  keltner_lower REAL,
  -- Support / Resistance
  pivot REAL,
  -- Composite scoring
  trend_z REAL,
  momentum_z REAL,
  volume_z REAL,
  volatility_z REAL,
  contract_z REAL,
  ml_z REAL,
  composite_score REAL,
  confidence REAL,               -- Calibrated confidence 0.0 - 1.0
  signal TEXT,                   -- 'buy', 'sell', 'hold'
  regime TEXT,                   -- 'bull', 'bear', 'sideways'
  PRIMARY KEY (ticker, ts)
);

CREATE INDEX IF NOT EXISTS idx_analysis_results_ts ON analysis_results(ts);
CREATE INDEX IF NOT EXISTS idx_analysis_results_signal ON analysis_results(signal, ts DESC);

-- Government contract data (populated from USASpending.gov)
CREATE TABLE IF NOT EXISTS gov_contracts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contract_id TEXT UNIQUE NOT NULL,
  ticker TEXT,                   -- Resolved ticker (NULL if unmapped)
  recipient TEXT NOT NULL,       -- Company name from USASpending
  agency TEXT,                   -- Awarding agency
  amount REAL,                   -- Total obligation amount in USD
  award_date TEXT,               -- ISO date string
  naics_code TEXT,               -- Industry classification
  description TEXT,              -- Contract description
  contract_score REAL,           -- Computed impact score
  fetched_at INTEGER NOT NULL    -- Unix timestamp when we fetched this
);

CREATE INDEX IF NOT EXISTS idx_gov_contracts_ticker ON gov_contracts(ticker);
CREATE INDEX IF NOT EXISTS idx_gov_contracts_award_date ON gov_contracts(award_date DESC);
CREATE INDEX IF NOT EXISTS idx_gov_contracts_fetched ON gov_contracts(fetched_at DESC);

-- Contract momentum — rolling aggregates per ticker
CREATE TABLE IF NOT EXISTS contract_momentum (
  ticker TEXT PRIMARY KEY,
  contracts_30d INTEGER DEFAULT 0,
  contracts_90d INTEGER DEFAULT 0,
  total_value_30d REAL DEFAULT 0,
  total_value_90d REAL DEFAULT 0,
  velocity REAL DEFAULT 0,       -- Rate of change in contract wins
  updated_at INTEGER NOT NULL
);

-- Metadata table for tracking data pipeline state
CREATE TABLE IF NOT EXISTS pipeline_metadata (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at INTEGER NOT NULL
);

-- Initialize pipeline metadata
INSERT OR IGNORE INTO pipeline_metadata (key, value, updated_at)
VALUES
  ('last_prune_date', '', 0),
  ('last_contract_fetch', '', 0),
  ('sp500_last_refresh', '', 0),
  ('schema_version', '1', strftime('%s', 'now'));
