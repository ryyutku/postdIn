-- src/storage/schema.sql

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS candidates (
  candidate_id      TEXT PRIMARY KEY,
  source            TEXT NOT NULL,
  source_ref        TEXT NOT NULL,
  title             TEXT NOT NULL,
  body              TEXT NOT NULL DEFAULT '',
  url               TEXT NOT NULL,
  created_at        TEXT NOT NULL,
  score             REAL NOT NULL DEFAULT 0,
  comments          INTEGER NOT NULL DEFAULT 0,
  velocity          REAL NOT NULL DEFAULT 0,
  keywords_matched  TEXT NOT NULL DEFAULT '[]',
  format_hint       TEXT NOT NULL DEFAULT 'unknown',
  dedup_hash        TEXT NOT NULL UNIQUE,
  raw               TEXT NOT NULL DEFAULT '{}',
  status            TEXT NOT NULL DEFAULT 'extracted',
  extracted_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_candidates_status ON candidates(status);
CREATE INDEX IF NOT EXISTS idx_candidates_source ON candidates(source, created_at);

CREATE TABLE IF NOT EXISTS candidate_media (
  media_id         TEXT PRIMARY KEY,
  candidate_id     TEXT NOT NULL REFERENCES candidates(candidate_id) ON DELETE RESTRICT,
  kind             TEXT NOT NULL,
  source_url       TEXT NOT NULL,
  local_path       TEXT NOT NULL DEFAULT '',
  width            INTEGER,
  height           INTEGER,
  duration_seconds REAL,
  is_primary       INTEGER NOT NULL DEFAULT 0,
  download_status  TEXT NOT NULL DEFAULT 'ok',
  created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_candidate ON candidate_media(candidate_id);

CREATE TABLE IF NOT EXISTS media_assessments (
  assessment_id     TEXT PRIMARY KEY,
  media_id          TEXT NOT NULL REFERENCES candidate_media(media_id) ON DELETE RESTRICT,
  usable            INTEGER NOT NULL,
  reason            TEXT NOT NULL,
  media_summary     TEXT NOT NULL DEFAULT '',
  extracted_text    TEXT NOT NULL DEFAULT '',
  relevance_score   REAL NOT NULL DEFAULT 0,
  safety_flags      TEXT NOT NULL DEFAULT '[]',
  suggested_format  TEXT NOT NULL DEFAULT 'unknown',
  duration_seconds  REAL,
  frames_analyzed   INTEGER NOT NULL DEFAULT 0,
  model_used        TEXT NOT NULL DEFAULT '',
  assessed_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assess_media ON media_assessments(media_id, assessed_at);

CREATE TABLE IF NOT EXISTS media_transcripts (
  media_id    TEXT PRIMARY KEY REFERENCES candidate_media(media_id) ON DELETE RESTRICT,
  transcript  TEXT NOT NULL,
  language    TEXT,
  created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS extraction_runs (
  run_id              TEXT PRIMARY KEY,
  source              TEXT NOT NULL,
  query_or_source_ref TEXT NOT NULL,
  started_at          TEXT NOT NULL,
  finished_at         TEXT,
  found               INTEGER NOT NULL DEFAULT 0,
  new                 INTEGER NOT NULL DEFAULT 0,
  errors              TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS grading_runs (
  run_id        TEXT PRIMARY KEY,
  model_used    TEXT NOT NULL,
  media_count   INTEGER NOT NULL DEFAULT 0,
  usable_count  INTEGER NOT NULL DEFAULT 0,
  started_at    TEXT NOT NULL,
  finished_at   TEXT
);

CREATE TABLE IF NOT EXISTS used_trends (
  dedup_hash    TEXT PRIMARY KEY,
  candidate_id  TEXT NOT NULL,
  first_used_at TEXT NOT NULL,
  last_used_at  TEXT NOT NULL,
  times_reused  INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS status_history (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  candidate_id  TEXT NOT NULL REFERENCES candidates(candidate_id) ON DELETE RESTRICT,
  from_status   TEXT,
  to_status     TEXT NOT NULL,
  changed_at    TEXT NOT NULL,
  reason        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_history_candidate ON status_history(candidate_id, changed_at);