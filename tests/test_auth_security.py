"""Security tests for authentication and access control, using real logins.

They check that private routes need a session, that one user can never reach
another user's data, that password hashes never leave the server and that
the session cookie cannot be forged.
"""
import json

from app import create_app
from app.models import get_password_hash
from tests.base import TEST_CONFIG
from tests.test_auth import PASSWORD, AuthTestCase

# Every route that must answer 401 without a session: (method, path).
PRIVATE_ROUTES = [
    ("GET", "/api/auth/me"),
    ("PATCH", "/api/auth/me"),
    ("PUT", "/api/auth/password"),
    ("GET", "/api/dreams"),
    ("GET", "/api/dreams/favorites"),
    ("POST", "/api/dreams"),
    ("GET", "/api/dreams/1"),
    ("PATCH", "/api/dreams/1"),
    ("DELETE", "/api/dreams/1"),
    ("PUT", "/api/dreams/1/favorite"),
    ("DELETE", "/api/dreams/1/favorite"),
]


class AccessControlTests(AuthTestCase):
    def test_private_routes_need_a_session(self):
        for method, path in PRIVATE_ROUTES:
            with self.subTest(method=method, path=path):
                response = self.client.open(path, method=method, json={})
                self.assertError(response, 401, "unauthorized")

    def test_private_routes_are_closed_again_after_logout(self):
        self.register("alice")
        self.client.post("/api/auth/logout")
        for method, path in PRIVATE_ROUTES:
            with self.subTest(method=method, path=path):
                self.assertError(self.client.open(path, method=method, json={}),
                                 401, "unauthorized")

    def test_public_auth_routes_work_without_a_session(self):
        self.assertEqual(self.register("alice").status_code, 201)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 204)
        response = self.client.post("/api/auth/login",
                                    json={"login": "alice", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)

    def test_users_cannot_reach_each_others_dreams(self):
        alice, bob = self.app.test_client(), self.app.test_client()
        self.register("alice", client=alice)
        self.register("bob", client=bob)
        dream = alice.post("/api/dreams", json={"content": "Alice's secret dream",
                                                "note": "private note"}).json
        path = f"/api/dreams/{dream['id']}"
        self.assertError(bob.get(path), 404, "not_found")
        self.assertError(bob.patch(path, json={"content": "changed by bob"}), 404, "not_found")
        self.assertError(bob.put(f"{path}/favorite"), 404, "not_found")
        self.assertError(bob.delete(path), 404, "not_found")
        bob_list = bob.get("/api/dreams", query_string={"search": "secret"}).json
        self.assertEqual((bob_list["dreams"], bob_list["total"]), ([], 0))
        self.assertEqual(alice.get(path).json["content"], "Alice's secret dream")

    def test_profile_routes_only_change_the_logged_in_user(self):
        alice, bob = self.app.test_client(), self.app.test_client()
        alice_id = self.register("alice", client=alice).json["id"]
        bob_id = self.register("bob", client=bob).json["id"]
        self.assertError(bob.patch("/api/auth/me", json={"id": alice_id, "username": "x_x"}),
                         400, "validation_error", "id")
        self.assertError(bob.patch("/api/auth/me", json={"user_id": alice_id}),
                         400, "validation_error", "user_id")
        bob.put("/api/auth/password",
                json={"current_password": PASSWORD, "new_password": "bob's new password"})
        self.assertEqual(alice.get("/api/auth/me").json["username"], "alice")
        login = self.app.test_client().post("/api/auth/login",
                                            json={"login": "alice", "password": PASSWORD})
        self.assertEqual(login.json["id"], alice_id)
        self.assertNotEqual(alice_id, bob_id)


class PasswordHashLeakTests(AuthTestCase):
    def test_no_response_contains_a_password_or_hash(self):
        """Run a full user journey and inspect every response body."""
        client = self.client
        responses = [self.register("alice")]
        alice_id = responses[0].json["id"]
        responses += [
            client.get("/api/auth/me"),
            client.patch("/api/auth/me", json={"username": "alice2"}),
            client.put("/api/auth/password",
                       json={"current_password": PASSWORD, "new_password": "second password"}),
            client.post("/api/auth/logout"),
            client.post("/api/auth/login", json={"login": "alice2", "password": "second password"}),
            client.post("/api/auth/login", json={"login": "alice2", "password": "wrong password"}),
            client.post("/api/dreams", json={"content": "A dream"}),
            client.get("/api/dreams"),
            client.get("/api/dreams", query_string={"search": "dream"}),
            self.register("alice2"),  # conflict error
            self.register("bob", password="short"),  # validation error
        ]
        stored_hash = get_password_hash(self.db, alice_id)
        for response in responses:
            body = response.get_data(as_text=True)
            with self.subTest(status=response.status_code, body=body[:80]):
                self.assertNotIn(stored_hash, body)
                self.assertNotIn("password_hash", body)
                for secret in (PASSWORD, "second password", "scrypt:", "pbkdf2:"):
                    self.assertNotIn(secret, body)

    def test_session_cookie_holds_only_the_user_id(self):
        user_id = self.register("alice").json["id"]
        with self.client.session_transaction() as session:
            self.assertEqual(dict(session), {"user_id": user_id})
        cookie = self.client.get_cookie("session")
        self.assertNotIn(PASSWORD, cookie.value)


class SessionCookieTests(AuthTestCase):
    def test_cookie_flags(self):
        response = self.register("alice")
        header = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Lax", header)

    def test_forged_or_foreign_cookies_are_rejected(self):
        self.register("alice")
        real_value = self.client.get_cookie("session").value
        other_app = create_app({**TEST_CONFIG, "DATABASE": self.db_path,
                                "SECRET_KEY": "a-different-secret"})
        other_client = other_app.test_client()
        other_client.set_cookie("session", real_value)  # signed with another key
        self.assertError(other_client.get("/api/auth/me"), 401, "unauthorized")

        for value in ("garbage", '{"user_id": 1}', real_value[:-3] + "abc"):
            with self.subTest(value=value):
                client = self.app.test_client()
                client.set_cookie("session", value)
                self.assertError(client.get("/api/auth/me"), 401, "unauthorized")

    def test_forms_from_other_sites_are_refused(self):
        """Only JSON is accepted: a plain HTML form cannot log in or change a password."""
        self.register("alice")
        form = {"login": "alice", "password": PASSWORD}
        self.assertError(self.client.post("/api/auth/login", data=form),
                         415, "unsupported_media_type")
        self.assertError(self.client.put("/api/auth/password", data={
            "current_password": PASSWORD, "new_password": "hacked password"}),
            415, "unsupported_media_type")
        self.assertError(self.client.post("/api/auth/register", data=json.dumps(form),
                                          content_type="text/plain"),
                         415, "unsupported_media_type")
