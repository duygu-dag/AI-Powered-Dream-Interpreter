"""Shared test helpers: every test gets its own temporary database.

Tests only use invented data (names like alice, addresses @example.test),
never real users, and never touch instance/dreams.sqlite3.
"""
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.db import connect, init_schema
from app.models import create_user
from app.security import SESSION_USER_KEY

TEST_CONFIG = {"TESTING": True, "SECRET_KEY": "test-secret-key"}


class DatabaseTestCase(unittest.TestCase):
    """Provides self.db: a connection to a new database with the full schema."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.db_path = Path(temp_dir.name) / "test.sqlite3"
        self.db = connect(self.db_path)
        self.addCleanup(self.db.close)  # cleanups run in reverse: close before delete
        init_schema(self.db)

    def make_user(self, name="alice"):
        """Create and commit a test user, e.g. alice / alice@example.test."""
        with self.db:
            return create_user(self.db, name, f"{name}@example.test", "test-password-hash")

    def count_rows(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


class ApiTestCase(DatabaseTestCase):
    """Adds self.app and self.client, which use the same temporary database."""

    def setUp(self):
        super().setUp()
        self.app = create_app({**TEST_CONFIG, "DATABASE": self.db_path})
        self.client = self.app.test_client()

    def log_in(self, user_id):
        """Simulate a logged-in browser (the real login route belongs to the auth module)."""
        with self.client.session_transaction() as session:
            session[SESSION_USER_KEY] = user_id

    def assertError(self, response, status, error, field=None):
        """Check the shared JSON error format: {"error", "message", optional "field"}."""
        self.assertEqual(response.status_code, status, response.data)
        self.assertTrue(response.is_json, response.data)
        self.assertEqual(response.json["error"], error)
        self.assertIsInstance(response.json["message"], str)
        if field is not None:
            self.assertEqual(response.json.get("field"), field)
