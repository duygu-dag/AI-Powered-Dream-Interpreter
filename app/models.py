import sqlite3
from dataclasses import dataclass
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY,
 username TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(trim(username)) > 0),
 email TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(trim(email)) > 0),
 password_hash TEXT NOT NULL CHECK(length(password_hash) > 0)
);
CREATE TABLE IF NOT EXISTS dreams (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 content TEXT NOT NULL CHECK(length(trim(content)) BETWEEN 1 AND 10000),
 interpretation TEXT,
 style TEXT,
 emotion TEXT,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS dreams_owner ON dreams(user_id, id DESC);
"""

@dataclass(frozen=True)
class User:
    id: int
    username: str
    email: str

@dataclass(frozen=True)
class Dream:
    id: int
    user_id: int
    content: str
    interpretation: str | None
    style: str | None
    emotion: str | None
    created_at: str

@contextmanager
def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            yield db
    finally:
        db.close()

def initialize(path):
    with database(path) as db:
        db.executescript(SCHEMA)

def create_user(db, username, email, password_hash):
    username, email = username.strip(), email.strip().lower()
    row = db.execute(
        "INSERT INTO users(username,email,password_hash) VALUES (?,?,?)",
        (username, email, password_hash))
    return User(row.lastrowid, username, email)

def save_dream(db, user_id, content, *, interpretation=None, style=None, emotion=None):
    if not isinstance(content, str) or not 1 <= len(content.strip()) <= 10000:
        raise ValueError("Dream text must contain 1 to 10000 characters.")
    row = db.execute(
        """INSERT INTO dreams(user_id,content,interpretation,style,emotion)
           VALUES (?,?,?,?,?)""",
        (user_id, content.strip(), interpretation, style, emotion))
    return Dream(**db.execute("SELECT * FROM dreams WHERE id=?", (row.lastrowid,)).fetchone())

def list_dreams(db, user_id):
    rows = db.execute("SELECT * FROM dreams WHERE user_id=? ORDER BY id DESC", (user_id,))
    return [Dream(**row) for row in rows]

def delete_dream(db, user_id, dream_id):
    return db.execute("DELETE FROM dreams WHERE user_id=? AND id=?",
                      (user_id, dream_id)).rowcount == 1
