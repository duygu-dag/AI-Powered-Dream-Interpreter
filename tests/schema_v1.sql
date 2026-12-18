-- Frozen copy of app/schema.sql at schema version 1. Do not edit.
-- tests/test_db.py uses it to check that version 1 databases are upgraded
-- without losing data.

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
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title      TEXT    CHECK (title IS NULL OR length(title) BETWEEN 1 AND 120),
    content    TEXT    NOT NULL CHECK (length(trim(content)) BETWEEN 1 AND 10000),
    dream_date TEXT    NOT NULL CHECK (date(dream_date) IS dream_date),  -- valid YYYY-MM-DD
    created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
-- Journal listing: one user's dreams, most recent dream date first.
CREATE INDEX IF NOT EXISTS idx_dreams_user_date ON dreams (user_id, dream_date DESC, id DESC);

CREATE TABLE IF NOT EXISTS interpretations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    dream_id   INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    style      TEXT    NOT NULL CHECK (length(style) BETWEEN 1 AND 50),
    content    TEXT    NOT NULL CHECK (length(trim(content)) > 0),
    model      TEXT,   -- name of the AI model that produced the text
    created_at TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_interpretations_dream ON interpretations (dream_id);

-- The primary keys below also serve as the dream_id index used by joins
-- and by ON DELETE CASCADE.
CREATE TABLE IF NOT EXISTS dream_symbols (
    dream_id INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    symbol   TEXT    NOT NULL CHECK (length(symbol) BETWEEN 1 AND 50),
    meaning  TEXT,
    PRIMARY KEY (dream_id, symbol)
);

CREATE TABLE IF NOT EXISTS dream_emotions (
    dream_id INTEGER NOT NULL REFERENCES dreams (id) ON DELETE CASCADE,
    emotion  TEXT    NOT NULL CHECK (length(emotion) BETWEEN 1 AND 50),
    score    REAL    CHECK (score IS NULL OR score BETWEEN 0 AND 1),  -- 0 = weak, 1 = strong
    PRIMARY KEY (dream_id, emotion)
);

PRAGMA user_version = 1;

COMMIT;
