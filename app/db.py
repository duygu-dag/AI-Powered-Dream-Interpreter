"""SQLite connection handling and the `flask init-db` command.

Usage in a route:

    db = get_db()
    with db:                      # one transaction:
        save_dream(db, ...)       #   commit if the block succeeds,
        add_interpretation(...)   #   roll back everything if it raises
"""
import sqlite3
from datetime import datetime
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 2  # must match `PRAGMA user_version` at the end of schema.sql

# Upgrade steps for databases created by an older schema.sql. The key is the
# version a step upgrades TO. Each step runs in one transaction (all or
# nothing) and only adds to the schema, so existing data is kept.
# Never change a step that is already merged: add a new one instead.
MIGRATIONS = {
    2: """
        ALTER TABLE dreams ADD COLUMN dream_type TEXT
            CHECK (dream_type IS NULL OR length(dream_type) BETWEEN 1 AND 30);
        ALTER TABLE dreams ADD COLUMN wake_mood TEXT
            CHECK (wake_mood IS NULL OR length(wake_mood) BETWEEN 1 AND 30);
        ALTER TABLE dreams ADD COLUMN note TEXT
            CHECK (note IS NULL OR length(note) BETWEEN 1 AND 5000);
        ALTER TABLE dreams ADD COLUMN is_favorite INTEGER NOT NULL DEFAULT 0
            CHECK (is_favorite IN (0, 1));
        ALTER TABLE dreams ADD COLUMN updated_at TEXT;
        ALTER TABLE interpretations ADD COLUMN is_outdated INTEGER NOT NULL DEFAULT 0
            CHECK (is_outdated IN (0, 1));
        ALTER TABLE dream_symbols ADD COLUMN is_outdated INTEGER NOT NULL DEFAULT 0
            CHECK (is_outdated IN (0, 1));
        ALTER TABLE dream_emotions ADD COLUMN is_outdated INTEGER NOT NULL DEFAULT 0
            CHECK (is_outdated IN (0, 1));
    """,
}


class SchemaError(RuntimeError):
    """The database was created with a different schema version."""


def connect(path):
    """Open a connection with the settings the whole project relies on."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row              # rows can be read like dicts
    connection.execute("PRAGMA foreign_keys = ON")    # SQLite turns them off by default
    return connection


def get_db():
    """Return the connection of the current request, opening it on first use."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(exception=None):
    """Close the request's connection. Changes not committed are discarded."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _table_names(db):
    """Names of the project's tables (SQLite's internal sqlite_* tables excluded)."""
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return [row["name"] for row in rows]


def schema_version(db):
    """The version stored in the database file (0 for a new, empty file)."""
    return db.execute("PRAGMA user_version").fetchone()[0]


def needs_upgrade(db):
    """True if the database has an older schema that MIGRATIONS can upgrade."""
    return bool(_table_names(db)) and 1 <= schema_version(db) < SCHEMA_VERSION


def _upgrade(db, target):
    """Run one migration step: all of it is applied, or none of it."""
    try:
        db.executescript(
            f"BEGIN; {MIGRATIONS[target]} PRAGMA user_version = {target}; COMMIT;"
        )
    except sqlite3.Error:
        if db.in_transaction:
            db.rollback()
        raise


def init_schema(db):
    """Create a new database, or upgrade an older one step by step. Data is kept."""
    if not _table_names(db):
        db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        return
    version = schema_version(db)
    if version > SCHEMA_VERSION:
        raise SchemaError(
            f"The database has schema version {version}, newer than this code "
            f"({SCHEMA_VERSION}). Update your branch (git pull) or run "
            "`flask init-db --reset` (existing data is backed up first)."
        )
    if version < 1:
        raise SchemaError(
            "The database was created by an early version of the project and cannot "
            "be upgraded automatically. Run `flask init-db --reset` to rebuild it "
            "(existing data is backed up first)."
        )
    for target in range(version + 1, SCHEMA_VERSION + 1):
        _upgrade(db, target)


def has_data(db):
    """Return True if any table contains at least one row."""
    # Table names come from sqlite_master, never from user input.
    return any(
        db.execute(f'SELECT 1 FROM "{name}" LIMIT 1').fetchone() for name in _table_names(db)
    )


def backup_database(db, path):
    """Copy the whole database next to `path` and return the copy's path."""
    path = Path(path)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = path.with_name(f"{path.stem}-backup-{stamp}.sqlite3")
    copy = sqlite3.connect(target)
    try:
        db.backup(copy)
    finally:
        copy.close()
    return target


def drop_all_tables(db):
    """Remove every table so the schema can be created from scratch."""
    db.execute("PRAGMA foreign_keys = OFF")  # lets tables be dropped in any order
    for name in _table_names(db):
        db.execute(f'DROP TABLE "{name}"')
    db.execute("PRAGMA user_version = 0")
    db.execute("PRAGMA foreign_keys = ON")


def init_db(reset=False):
    """Create or upgrade the app's database and return the backup path, if any.

    Before an upgrade, and before reset=True drops all tables, a backup copy
    of the database file is written if it contains any data.
    """
    db = get_db()
    backup = None
    if (reset or needs_upgrade(db)) and has_data(db):
        backup = backup_database(db, current_app.config["DATABASE"])
    if reset:
        drop_all_tables(db)
    init_schema(db)
    return backup


@click.command("init-db")
@click.option("--reset", is_flag=True,
              help="Drop all tables and recreate them. Existing data is backed up first.")
@with_appcontext
def init_db_command(reset):
    """Create or upgrade the database. Safe to run again: existing data is kept."""
    path = current_app.config["DATABASE"]
    if reset:
        click.confirm(f"Drop all tables in {path}?", abort=True)
    old_version = schema_version(get_db())
    upgrading = not reset and needs_upgrade(get_db())
    try:
        backup = init_db(reset=reset)
    except SchemaError as error:
        raise click.ClickException(str(error)) from error
    if backup:
        click.echo(f"Backed up the previous data to {backup}")
    if upgrading:
        click.echo(f"Upgraded from schema version {old_version}; existing data was kept.")
    click.echo(f"Database ready (schema version {SCHEMA_VERSION}): {path}")


def init_app(app):
    """Register the connection cleanup and the CLI command with the app."""
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
