CREATE TABLE IF NOT EXISTS offers (
  id TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  url TEXT NOT NULL,
  title TEXT NOT NULL,
  company TEXT NOT NULL,
  company_type TEXT NOT NULL DEFAULT 'unknown',
  seniority TEXT NOT NULL DEFAULT 'unknown',
  work_mode TEXT NOT NULL DEFAULT 'unknown',
  language_of_ad TEXT NOT NULL DEFAULT 'unknown',
  description TEXT NOT NULL DEFAULT '',
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  closed_at TEXT,
  dedupe_key TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offer_locations (
  offer_id TEXT NOT NULL,
  city TEXT NOT NULL,
  country TEXT NOT NULL DEFAULT 'unknown',
  is_poland INTEGER NOT NULL DEFAULT 0,
  FOREIGN KEY (offer_id) REFERENCES offers(id)
);

CREATE TABLE IF NOT EXISTS salaries (
  offer_id TEXT NOT NULL,
  contract TEXT NOT NULL,
  min_raw REAL,
  max_raw REAL,
  currency TEXT NOT NULL,
  period TEXT NOT NULL,
  gross_net TEXT NOT NULL,
  min_pln_month REAL,
  max_pln_month REAL,
  min_pln_hour REAL,
  max_pln_hour REAL,
  FOREIGN KEY (offer_id) REFERENCES offers(id)
);

CREATE TABLE IF NOT EXISTS skills (
  offer_id TEXT NOT NULL,
  skill TEXT NOT NULL,
  raw_skill TEXT NOT NULL,
  kind TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS offer_groups (
  offer_id TEXT NOT NULL,
  "group" TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
  date TEXT NOT NULL,
  offer_id TEXT NOT NULL,
  PRIMARY KEY (date, offer_id)
);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  source TEXT NOT NULL,
  offers_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,
  error TEXT
);

CREATE TABLE IF NOT EXISTS saved_views (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  filters_json TEXT NOT NULL,
  is_default INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
