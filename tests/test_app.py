"""Tests for the application factory and the shared integration points."""
from flask import g, session

from app import create_app
from app.db import SCHEMA_VERSION
from app.security import log_in_user, log_out_user
from tests.base import TEST_CONFIG, ApiTestCase


class AppFactoryTests(ApiTestCase):
    def test_secret_key_is_required(self):
        with self.assertRaises(RuntimeError):
            create_app({"DATABASE": self.db_path, "SECRET_KEY": None})

    def test_team_blueprints_are_registered(self):
        self.assertLessEqual({"dreams", "auth", "ai", "pages"}, set(self.app.blueprints))

    def test_safe_defaults_and_ai_categories(self):
        config = self.app.config
        self.assertEqual(config["MAX_CONTENT_LENGTH"], 1024 * 1024)
        self.assertTrue(config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(config["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertIn("psychological", config["INTERPRETATION_STYLES"])
        self.assertIn("fear", config["EMOTION_CATEGORIES"])

    def test_health_reports_ready_database(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"status": "ok", "schema_version": SCHEMA_VERSION})

    def test_health_reports_missing_database(self):
        app = create_app({**TEST_CONFIG, "DATABASE": self.db_path.with_name("empty.sqlite3")})
        self.assertError(app.test_client().get("/api/health"), 503, "database_not_ready")


class SessionHelperTests(ApiTestCase):
    def test_log_in_and_log_out_helpers(self):
        alice = self.make_user()
        with self.app.test_request_context():
            session["leftover"] = "old data"
            log_in_user(alice)
            self.assertEqual(dict(session), {"user_id": alice.id})  # old session data is cleared
            self.assertEqual(g.user, alice)
            log_out_user()
            self.assertEqual(dict(session), {})
            self.assertIsNone(g.user)
