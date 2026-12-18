"""Tests for the auth API (/api/auth): registration, login, logout, profile, password.

Only invented users (alice, bob @example.test) and invented passwords are used.
"""
from werkzeug.security import check_password_hash

from app.models import get_password_hash, get_user_by_username
from app.security import SESSION_USER_KEY
from tests.base import ApiTestCase

PASSWORD = "correct horse battery"


class AuthTestCase(ApiTestCase):
    def register(self, username="alice", email=None, password=PASSWORD, client=None):
        client = client or self.client
        return client.post("/api/auth/register", json={
            "username": username,
            "email": email or f"{username}@example.test",
            "password": password,
        })

    def session_user_id(self, client=None):
        with (client or self.client).session_transaction() as session:
            return session.get(SESSION_USER_KEY)


class RegistrationTests(AuthTestCase):
    def test_register_creates_user_and_logs_in(self):
        response = self.register()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(set(response.json), {"id", "username", "email", "created_at"})
        self.assertEqual(response.json["username"], "alice")
        self.assertEqual(response.json["email"], "alice@example.test")
        self.assertEqual(self.session_user_id(), response.json["id"])
        self.assertEqual(self.client.get("/api/dreams").status_code, 200)

    def test_password_is_stored_only_as_a_hash(self):
        user_id = self.register().json["id"]
        stored = get_password_hash(self.db, user_id)
        self.assertNotEqual(stored, PASSWORD)
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(check_password_hash(stored, PASSWORD))

    def test_same_password_gets_a_different_hash_per_user(self):
        alice = self.register("alice").json["id"]
        bob = self.register("bob").json["id"]
        self.assertNotEqual(get_password_hash(self.db, alice), get_password_hash(self.db, bob))

    def test_input_is_normalized(self):
        response = self.register("  alice ", email="  Alice@Example.TEST ")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json["username"], "alice")
        self.assertEqual(response.json["email"], "alice@example.test")

    def test_duplicate_username_or_email_is_a_conflict(self):
        self.register("alice")
        self.assertError(self.register("ALICE", email="other@example.test"),
                         409, "conflict", "username")
        self.assertError(self.register("alice2", email="ALICE@example.test"),
                         409, "conflict", "email")
        self.assertEqual(self.count_rows("users"), 1)

    def test_invalid_input_is_rejected(self):
        cases = [
            ({"username": "al", "email": "a@example.test", "password": PASSWORD}, "username"),
            ({"username": "al ice", "email": "a@example.test", "password": PASSWORD}, "username"),
            ({"email": "a@example.test", "password": PASSWORD}, "username"),
            ({"username": "alice", "email": "not-an-email", "password": PASSWORD}, "email"),
            ({"username": "alice", "password": PASSWORD}, "email"),
            ({"username": "alice", "email": "a@example.test", "password": "short"}, "password"),
            ({"username": "alice", "email": "a@example.test", "password": "x" * 129}, "password"),
            ({"username": "alice", "email": "a@example.test", "password": " " * 10}, "password"),
            ({"username": "alice", "email": "a@example.test", "password": 12345678}, "password"),
            ({"username": "alice", "email": "a@example.test"}, "password"),
        ]
        for body, field in cases:
            with self.subTest(body=body):
                response = self.client.post("/api/auth/register", json=body)
                self.assertError(response, 400, "validation_error", field)
        self.assertEqual(self.count_rows("users"), 0)
        self.assertIsNone(self.session_user_id())

    def test_password_length_limits_are_inclusive(self):
        self.assertEqual(self.register("alice", password="x" * 8).status_code, 201)
        self.assertEqual(self.register("bob", password="y" * 128).status_code, 201)

    def test_body_must_be_a_json_object(self):
        self.assertError(self.client.post("/api/auth/register", data="username=alice"),
                         415, "unsupported_media_type")
        self.assertError(self.client.post("/api/auth/register", json=["alice"]),
                         400, "validation_error")

    def test_user_id_in_the_body_is_ignored(self):
        bob = self.make_user("bob")
        response = self.client.post("/api/auth/register", json={
            "username": "alice", "email": "alice@example.test",
            "password": PASSWORD, "id": bob.id, "user_id": bob.id,
        })
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.json["id"], bob.id)
        self.assertIsNotNone(get_user_by_username(self.db, "alice"))


class LoginLogoutTests(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.alice_id = self.register("alice").json["id"]
        self.client.post("/api/auth/logout")

    def login(self, login="alice", password=PASSWORD, client=None):
        return (client or self.client).post("/api/auth/login",
                                            json={"login": login, "password": password})

    def test_login_with_username_or_email_case_insensitive(self):
        for name in ("alice", "ALICE", " alice ", "alice@example.test", "Alice@Example.Test"):
            with self.subTest(login=name):
                response = self.login(name)
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.json["id"], self.alice_id)
                self.assertEqual(set(response.json), {"id", "username", "email", "created_at"})
                self.assertEqual(self.session_user_id(), self.alice_id)
                self.client.post("/api/auth/logout")

    def test_wrong_password_and_unknown_user_get_the_same_answer(self):
        wrong_password = self.login("alice", "wrong password!")
        unknown_user = self.login("nobody", PASSWORD)
        unknown_email = self.login("nobody@example.test", PASSWORD)
        for response in (wrong_password, unknown_user, unknown_email):
            self.assertError(response, 401, "invalid_credentials")
        self.assertEqual(wrong_password.json, unknown_user.json)
        self.assertEqual(wrong_password.json, unknown_email.json)
        self.assertIsNone(self.session_user_id())

    def test_password_is_case_sensitive_and_not_trimmed(self):
        self.assertError(self.login("alice", PASSWORD.upper()), 401, "invalid_credentials")
        self.assertError(self.login("alice", f" {PASSWORD} "), 401, "invalid_credentials")

    def test_missing_fields_are_validation_errors(self):
        cases = [({"password": PASSWORD}, "login"), ({"login": "  ", "password": PASSWORD}, "login"),
                 ({"login": 5, "password": PASSWORD}, "login"), ({"login": "alice"}, "password"),
                 ({"login": "alice", "password": ""}, "password"),
                 ({"login": "alice", "password": None}, "password")]
        for body, field in cases:
            with self.subTest(body=body):
                self.assertError(self.client.post("/api/auth/login", json=body),
                                 400, "validation_error", field)

    def test_login_starts_a_fresh_session(self):
        with self.client.session_transaction() as session:
            session["leftover"] = "data from before login"
        self.login()
        with self.client.session_transaction() as session:
            self.assertEqual(dict(session), {SESSION_USER_KEY: self.alice_id})

    def test_logging_in_as_someone_else_replaces_the_session(self):
        bob_id = self.register("bob").json["id"]  # registering logs bob in
        self.assertEqual(self.session_user_id(), bob_id)
        self.login("alice")
        self.assertEqual(self.session_user_id(), self.alice_id)
        self.assertEqual(self.client.get("/api/auth/me").json["id"], self.alice_id)

    def test_logout_ends_the_session(self):
        self.login()
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        response = self.client.post("/api/auth/logout")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.data, b"")
        self.assertIsNone(self.session_user_id())
        self.assertError(self.client.get("/api/auth/me"), 401, "unauthorized")
        self.assertError(self.client.get("/api/dreams"), 401, "unauthorized")

    def test_logout_when_logged_out_is_harmless(self):
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)

    def test_logout_needs_post(self):
        self.assertError(self.client.get("/api/auth/logout"), 405, "method_not_allowed")

    def test_sessions_of_different_browsers_are_independent(self):
        other_browser = self.app.test_client()
        self.login()
        self.login("alice", client=other_browser)
        self.client.post("/api/auth/logout")
        self.assertEqual(other_browser.get("/api/auth/me").status_code, 200)


class ProfileTests(AuthTestCase):
    def test_me_requires_login(self):
        self.assertError(self.client.get("/api/auth/me"), 401, "unauthorized")

    def test_me_returns_user_and_counts(self):
        alice_id = self.register("alice").json["id"]
        for text in ("first", "second", "third"):
            self.client.post("/api/dreams", json={"content": text})
        dream_id = self.client.get("/api/dreams").json["dreams"][0]["id"]
        self.client.put(f"/api/dreams/{dream_id}/favorite")
        response = self.client.get("/api/auth/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["id"], alice_id)
        self.assertEqual(response.json["username"], "alice")
        self.assertEqual(response.json["dream_count"], 3)
        self.assertEqual(response.json["favorite_count"], 1)
        self.assertNotIn("password_hash", response.json)
        self.assertNotIn("password", response.json)

    def test_me_of_deleted_account_logs_out(self):
        self.register("alice")
        with self.db:
            self.db.execute("DELETE FROM users")
        self.assertError(self.client.get("/api/auth/me"), 401, "unauthorized")
        self.assertIsNone(self.session_user_id())
