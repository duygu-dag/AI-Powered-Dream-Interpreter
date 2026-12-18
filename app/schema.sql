-- Database schema of the AI-Powered Dream Interpreter (owner: Duygu Dağ).
-- This file creates a NEW database at the latest version. Existing databases
-- are upgraded by the steps in MIGRATIONS (app/db.py), so data is kept.
--
-- Rules for the team:
-- * Change this file only through a pull request. For every change:
--   1. add new columns at the END of their table here,
--   2. add the same change as a new step in MIGRATIONS in app/db.py,
--   3. increase SCHEMA_VERSION in app/db.py and the PRAGMA at the end.
--   tests/test_db.py checks that new and upgraded databases are identical.
-- * Timestamps (created_at, updated_at) are UTC in ISO 8601: 2026-12-18T09:30:00Z.
-- * dream_date is the calendar day of the dream in YYYY-MM-DD format.
-- * Booleans are INTEGER 0/1 (SQLite has no boolean type).
-- * Deleting a user deletes their dreams; deleting a dream deletes its
--   interpretations, symbols and emotions (ON DELETE CASCADE).
-- * AI styles, symbols and emotions are free text (lower-case, max 50 chars),
--   so the AI module can change its categories without a schema change.

BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,  -- ids are never reused
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE
                          CHECK (length(username) BETWEEN 3 AND 30),
    email         TEXT    NOT NULL UNIQUE COLLATE NOCASE
                          CHECK (length(email) BETWEEN 3 AND 254),
    password_hash TEXT    NOT NULL CHECK (length(password_hash) > 0),
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS dreams (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title       TEXT    CHECK (title IS NULL OR length(title) BETWEEN 1 AND 120),
    content     TEXT    NOT NULL CHECK (length(trim(content)) BETWEEN 1 AND 10000),
    dream_date  TEXT    NOT NULL CHECK (date(dream_date) IS dream_date),  -- valid YYYY-MM-DD
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- added in version 2 --
    dream_type  TEXT    CHECK (dream_type IS NULL OR length(dream_type) BETWEEN 1 AND 30),
    wake_mood   TEXT    CHECK (wake_mood IS NULL OR length(wake_mood) BETWEEN 1 AND 30),
    note        TEXT    CHECK (note IS NULL OR length(note) BETWEEN 1 AND 5000),  -- private
    is_favorite INTEGER NOT NULL DEFAULT 0 CHECK (is_favorite IN (0, 1)),
    updated_at  TEXT    -- NULL until the user edits the dream
);
-- Journal listing: one user's dreams, most recent dream date first.
CREATE INDEX IF NOT EXISTS idx_dreams_user_date ON dreams (user_id, dream_date DESC, id DESC);

CREATE TABLE IF NOT EXISTS interpretations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    dream_id    INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    style       TEXT    NOT NULL CHECK (length(style) BETWEEN 1 AND 50),
    content     TEXT    NOT NULL CHECK (length(trim(content)) > 0),
    model       TEXT,   -- name of the AI model that produced the text
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- added in version 2: 1 = the dream text changed after this was created --
    is_outdated INTEGER NOT NULL DEFAULT 0 CHECK (is_outdated IN (0, 1))
);
CREATE INDEX IF NOT EXISTS idx_interpretations_dream ON interpretations (dream_id);

-- The primary keys below also serve as the dream_id index used by joins
-- and by ON DELETE CASCADE.
CREATE TABLE IF NOT EXISTS dream_symbols (
    dream_id    INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    symbol      TEXT    NOT NULL CHECK (length(symbol) BETWEEN 1 AND 50),
    meaning     TEXT,
    is_outdated INTEGER NOT NULL DEFAULT 0 CHECK (is_outdated IN (0, 1)),  -- version 2
    PRIMARY KEY (dream_id, symbol)
);

CREATE TABLE IF NOT EXISTS dream_emotions (
    dream_id    INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    emotion     TEXT    NOT NULL CHECK (length(emotion) BETWEEN 1 AND 50),
    score       REAL    CHECK (score IS NULL OR score BETWEEN 0 AND 1),  -- 0 = weak, 1 = strong
    is_outdated INTEGER NOT NULL DEFAULT 0 CHECK (is_outdated IN (0, 1)),  -- version 2
    PRIMARY KEY (dream_id, emotion)
);

PRAGMA user_version = 2;

COMMIT;
