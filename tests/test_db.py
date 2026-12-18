"""Tests for the schema, migrations, constraints, CASCADE rules, transactions and `flask init-db`."""
import sqlite3
from pathlib import Path
from unittest import mock

from app import create_app
from app.db import (
    MIGRATIONS,
    SCHEMA_PATH,
    SCHEMA_VERSION,
    SchemaError,
    connect,
    get_db,
    init_schema,
    schema_version,
)
from app.models import (
    add_interpretation,
    delete_user,
    get_dream,
    list_dream_emotions,
    list_dream_symbols,
    list_interpretations,
    save_dream,
    set_dream_emotions,
    set_dream_symbols,
    update_dream,
)
from tests.base import TEST_CONFIG, ApiTestCase, DatabaseTestCase

TABLES = {"users", "dreams", "interpretations", "dream_symbols", "dream_emotions"}
SCHEMA_V1_PATH = Path(__file__).with_name("schema_v1.sql")  # frozen copy of the first schema


def make_v1_database(path):
    """Create a database exactly as schema version 1 did, with one row in every table."""
    db = connect(path)
    db.executescript(SCHEMA_V1_PATH.read_text(encoding="utf-8"))
    with db:
        db.execute("INSERT INTO users (username, email, password_hash)"
                   " VALUES ('alice', 'alice@example.test', 'test-password-hash')")
        db.execute("INSERT INTO dreams (user_id, title, content, dream_date)"
                   " VALUES (1, 'Old dream', 'I saw the sea', '2025-01-02')")
        db.execute("INSERT INTO interpretations (dream_id, style, content)"
                   " VALUES (1, 'symbolic', 'The sea stands for emotions.')")
        db.execute("INSERT INTO dream_symbols (dream_id, symbol) VALUES (1, 'sea')")
        db.execute("INSERT INTO dream_emotions (dream_id, emotion, score) VALUES (1, 'calm', 0.5)")
    return db


def describe_schema(db):
    """Columns (name, type, NOT NULL, default, primary key) and indexes of every table."""
    return {
        table: (
            [tuple(column)[1:] for column in db.execute(f"PRAGMA table_info({table})")],
            sorted(tuple(index)[1:3] for index in db.execute(f"PRAGMA index_list({table})")),
        )
        for table in TABLES
    }


class SchemaTests(DatabaseTestCase):
    def table_names(self):
        rows = self.db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
        return {row["name"] for row in rows}

    def test_creates_all_tables_and_sets_version(self):
        self.assertEqual(self.table_names(), TABLES)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def test_running_init_again_keeps_data(self):
        self.make_user()
        init_schema(self.db)
        self.assertEqual(self.count_rows("users"), 1)

    def test_outdated_database_is_rejected(self):
        old = connect(self.db_path.with_name("old.sqlite3"))
        self.addCleanup(old.close)
        old.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")  # an old schema, version 0
        with self.assertRaises(SchemaError):
            init_schema(old)

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute(
                "INSERT INTO dreams (user_id, content, dream_date) VALUES (999, 'moon', '2025-12-01')"
            )

    def test_check_constraints_protect_the_data(self):
        user = self.make_user()
        with self.db:
            dream = save_dream(self.db, user.id, "moon")
        bad_statements = [
            ("INSERT INTO users (username, email, password_hash) VALUES ('ab', 'b@example.test', 'h')", ()),
            ("INSERT INTO dreams (user_id, content, dream_date) VALUES (?, '   ', '2025-12-01')", (user.id,)),
            ("INSERT INTO dreams (user_id, content, dream_date) VALUES (?, 'moon', '2025-02-30')", (user.id,)),
            ("INSERT INTO dreams (user_id, content, dream_date) VALUES (?, 'moon', '01.12.2025')", (user.id,)),
            ("INSERT INTO dream_emotions (dream_id, emotion, score) VALUES (?, 'joy', 1.5)", (dream.id,)),
            ("INSERT INTO interpretations (dream_id, style, content) VALUES (?, '', 'text')", (dream.id,)),
            ("UPDATE dreams SET is_favorite = 2 WHERE id = ?", (dream.id,)),
            ("UPDATE dreams SET note = '' WHERE id = ?", (dream.id,)),
            ("UPDATE dreams SET dream_type = '' WHERE id = ?", (dream.id,)),
            ("INSERT INTO dream_symbols (dream_id, symbol, is_outdated) VALUES (?, 'sea', 5)", (dream.id,)),
        ]
        for sql, params in bad_statements:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), self.db:
                self.db.execute(sql, params)

    def test_deleting_a_user_deletes_everything_they_own(self):
        user = self.make_user()
        with self.db:
            dream = save_dream(self.db, user.id, "I was flying")
            add_interpretation(self.db, user.id, dream.id, "psychological", "Freedom.")
            set_dream_symbols(self.db, user.id, dream.id, [{"symbol": "sky"}])
            set_dream_emotions(self.db, user.id, dream.id, [{"emotion": "joy", "score": 0.9}])
            delete_user(self.db, user.id)
        for table in TABLES:
            self.assertEqual(self.count_rows(table), 0, table)

    def test_user_ids_are_never_reused(self):
        # A reused id would let an old session cookie log in as a new user.
        self.make_user("alice")
        bob = self.make_user("bob")
        with self.db:
            delete_user(self.db, bob.id)
        carol = self.make_user("carol")
        self.assertGreater(carol.id, bob.id)

    def test_transaction_rolls_back_on_error(self):
        user = self.make_user()
        with self.assertRaises(RuntimeError):
            with self.db:
                save_dream(self.db, user.id, "saved first")
                raise RuntimeError("a later step failed")
        self.assertEqual(self.count_rows("dreams"), 0)


class InitDbCommandTests(ApiTestCase):
    def run_command(self, *args, user_input=None, app=None):
        runner = (app or self.app).test_cli_runner()
        return runner.invoke(args=["init-db", *args], input=user_input)

    def test_creates_a_new_database(self):
        path = self.db_path.with_name("fresh.sqlite3")
        result = self.run_command(app=create_app({**TEST_CONFIG, "DATABASE": path}))
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Database ready", result.output)
        fresh = connect(path)
        self.addCleanup(fresh.close)
        self.assertEqual(fresh.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def test_reset_backs_up_existing_data_first(self):
        self.make_user()
        result = self.run_command("--reset", user_input="y\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.count_rows("users"), 0)
        backups = list(self.db_path.parent.glob("test-backup-*.sqlite3"))
        self.assertEqual(len(backups), 1, result.output)
        backup = connect(backups[0])
        self.addCleanup(backup.close)
        self.assertEqual(backup.execute("SELECT count(*) FROM users").fetchone()[0], 1)

    def test_reset_of_empty_database_makes_no_backup(self):
        result = self.run_command("--reset", user_input="y\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(list(self.db_path.parent.glob("*-backup-*")), [])

    def test_reset_can_be_cancelled(self):
        self.make_user()
        result = self.run_command("--reset", user_input="n\n")
        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.count_rows("users"), 1)

    def test_outdated_database_gives_clear_message(self):
        path = self.db_path.with_name("old.sqlite3")
        old = connect(path)
        old.execute("CREATE TABLE dreams (id INTEGER PRIMARY KEY)")
        old.close()
        result = self.run_command(app=create_app({**TEST_CONFIG, "DATABASE": path}))
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("init-db --reset", result.output)

    def test_upgrade_backs_up_and_keeps_data(self):
        path = self.db_path.with_name("v1.sqlite3")
        make_v1_database(path).close()
        result = self.run_command(app=create_app({**TEST_CONFIG, "DATABASE": path}))
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Upgraded from schema version 1", result.output)
        upgraded = connect(path)
        self.addCleanup(upgraded.close)
        self.assertEqual(schema_version(upgraded), SCHEMA_VERSION)
        self.assertEqual(upgraded.execute("SELECT count(*) FROM dreams").fetchone()[0], 1)
        backups = list(path.parent.glob("v1-backup-*.sqlite3"))
        self.assertEqual(len(backups), 1, result.output)
        backup = connect(backups[0])
        self.addCleanup(backup.close)
        self.assertEqual(schema_version(backup), 1)  # the copy is the untouched old database

    def test_one_connection_per_request(self):
        with self.app.app_context():
            self.assertIs(get_db(), get_db())


class MigrationTests(DatabaseTestCase):
    """Older databases are upgraded in place, without losing data."""

    def setUp(self):
        super().setUp()
        self.old = make_v1_database(self.db_path.with_name("v1.sqlite3"))
        self.addCleanup(self.old.close)

    def test_every_version_has_a_migration(self):
        self.assertEqual(sorted(MIGRATIONS), list(range(2, SCHEMA_VERSION + 1)))
        self.assertIn(f"PRAGMA user_version = {SCHEMA_VERSION};",
                      SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_upgrade_keeps_existing_data(self):
        init_schema(self.old)
        self.assertEqual(schema_version(self.old), SCHEMA_VERSION)
        dream = get_dream(self.old, 1, 1)
        self.assertEqual((dream.title, dream.content, dream.dream_date),
                         ("Old dream", "I saw the sea", "2025-01-02"))
        self.assertEqual((dream.dream_type, dream.wake_mood, dream.note, dream.is_favorite,
                          dream.updated_at), (None, None, None, False, None))
        self.assertFalse(list_interpretations(self.old, 1, 1)[0].is_outdated)
        self.assertEqual(len(list_dream_symbols(self.old, 1, 1)), 1)
        self.assertEqual(len(list_dream_emotions(self.old, 1, 1)), 1)
        with self.old:  # the new features work on the upgraded data
            edited = update_dream(self.old, 1, 1, {"content": "I swam in the sea"})
        self.assertIsNotNone(edited.updated_at)
        self.assertTrue(list_interpretations(self.old, 1, 1)[0].is_outdated)

    def test_upgraded_database_matches_a_new_one(self):
        init_schema(self.old)
        self.assertEqual(describe_schema(self.old), describe_schema(self.db))

    def test_running_init_again_after_upgrade_changes_nothing(self):
        init_schema(self.old)
        init_schema(self.old)
        self.assertEqual(schema_version(self.old), SCHEMA_VERSION)
        self.assertEqual(self.old.execute("SELECT count(*) FROM dreams").fetchone()[0], 1)

    def test_failed_upgrade_changes_nothing(self):
        broken = {2: "ALTER TABLE dreams ADD COLUMN dream_type TEXT;"
                     " ALTER TABLE no_such_table ADD COLUMN x TEXT;"}
        before = describe_schema(self.old)
        with mock.patch.dict(MIGRATIONS, broken), self.assertRaises(sqlite3.OperationalError):
            init_schema(self.old)
        self.assertEqual(schema_version(self.old), 1)
        self.assertEqual(describe_schema(self.old), before)  # first ALTER was rolled back
        self.assertFalse(self.old.in_transaction)

    def test_newer_database_is_rejected(self):
        self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
        with self.assertRaises(SchemaError) as caught:
            init_schema(self.db)
        self.assertIn("git pull", str(caught.exception))
