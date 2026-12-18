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
