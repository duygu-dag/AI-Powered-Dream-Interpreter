"""Tests for the /api/dreams endpoints, session handling and JSON errors."""
from datetime import date, timedelta

from app.models import add_interpretation, delete_user, set_dream_emotions, set_dream_symbols
from tests.base import ApiTestCase

URL = "/api/dreams"
DREAM_FIELDS = {"id", "user_id", "title", "content", "dream_date", "dream_type", "wake_mood",
                "note", "is_favorite", "created_at", "updated_at"}


class DreamApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")

    def create(self, content="I saw the moon", **fields):
        return self.client.post(URL, json={"content": content, **fields})

    def test_every_endpoint_requires_login(self):
        requests = [("get", URL), ("post", URL), ("get", f"{URL}/1"), ("patch", f"{URL}/1"),
                    ("delete", f"{URL}/1"), ("get", f"{URL}/favorites"),
                    ("put", f"{URL}/1/favorite"), ("delete", f"{URL}/1/favorite")]
        for method, path in requests:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, json={"content": "moon"})
                self.assertError(response, 401, "unauthorized")
        self.assertEqual(self.count_rows("dreams"), 0)

    def test_session_of_deleted_user_is_rejected_and_cleared(self):
        self.log_in(self.bob.id)
        with self.db:
            delete_user(self.db, self.bob.id)
        self.assertError(self.client.get(URL), 401, "unauthorized")
        self.assertError(self.create(), 401, "unauthorized")
        with self.client.session_transaction() as session:
            self.assertNotIn("user_id", session)

    def test_invalid_session_values_are_rejected(self):
        for value in (999, "1", True, None, 2**63, 10**20):
            with self.subTest(value=value):
                self.log_in(value)
                self.assertError(self.client.get(URL), 401, "unauthorized")

    def test_create_dream(self):
        self.log_in(self.alice.id)
        response = self.create("  I was flying over Ankara  ", title="Flight",
                               dream_date="2025-06-01", user_id=self.bob.id)
        self.assertEqual(response.status_code, 201)
        body = response.json
        self.assertEqual(set(body), DREAM_FIELDS)
        self.assertEqual(body["user_id"], self.alice.id)  # owner comes from the session
        self.assertEqual(body["content"], "I was flying over Ankara")
        self.assertEqual((body["title"], body["dream_date"]), ("Flight", "2025-06-01"))

    def test_create_dream_validation_errors(self):
        self.log_in(self.alice.id)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        cases = [
            ({}, "content"),
            ({"content": "   "}, "content"),
            ({"content": "x" * 10_001}, "content"),
            ({"content": 123}, "content"),
            ({"content": "moon", "title": "t" * 121}, "title"),
            ({"content": "moon", "dream_date": "2025-02-30"}, "dream_date"),
            ({"content": "moon", "dream_date": tomorrow}, "dream_date"),
        ]
        for body, field in cases:
            with self.subTest(body=str(body)[:40]):
                self.assertError(self.client.post(URL, json=body), 400, "validation_error", field)
        self.assertError(self.client.post(URL, json=["moon"]), 400, "validation_error")
        self.assertEqual(self.count_rows("dreams"), 0)

    def test_body_must_be_json(self):
        self.log_in(self.alice.id)
        form = self.client.post(URL, data="content=moon",
                                content_type="application/x-www-form-urlencoded")
        self.assertError(form, 415, "unsupported_media_type")
        broken = self.client.post(URL, data="{broken", content_type="application/json")
        self.assertError(broken, 400, "bad_request")

    def test_request_body_size_is_limited(self):
        self.log_in(self.alice.id)
        response = self.create("x" * (1024 * 1024 + 1))
        self.assertError(response, 413, "request_entity_too_large")

    def test_list_returns_only_own_dreams_newest_first(self):
        self.log_in(self.alice.id)
        older = self.create("older", dream_date="2025-01-01").json
        newer = self.create("newer").json
        self.log_in(self.bob.id)
        self.create("bob's dream")
        self.log_in(self.alice.id)
        body = self.client.get(URL).json
        self.assertEqual([d["id"] for d in body["dreams"]], [newer["id"], older["id"]])
        self.assertEqual((body["total"], body["limit"], body["offset"]), (2, 20, 0))

    def test_list_pagination(self):
        self.log_in(self.alice.id)
        newest_first = [self.create(f"dream {n}").json["id"] for n in range(3)][::-1]
        body = self.client.get(f"{URL}?limit=2&offset=1").json
        self.assertEqual([d["id"] for d in body["dreams"]], newest_first[1:3])
        self.assertEqual(body["total"], 3)  # all dreams, not just this page
        for query, field in (("limit=abc", "limit"), ("limit=0", "limit"),
                             ("limit=101", "limit"), ("offset=-1", "offset")):
            with self.subTest(query=query):
                self.assertError(self.client.get(f"{URL}?{query}"), 400, "validation_error", field)

    def test_numbers_beyond_sqlite_range_give_clean_errors(self):
        # SQLite stores integers up to 2**63 - 1; larger values must not cause a 500.
        self.log_in(self.alice.id)
        huge = "99999999999999999999"
        too_many_digits = "9" * 5000  # beyond Python's int() digit limit
        for query, field in ((f"offset={huge}", "offset"), (f"limit={huge}", "limit"),
                             (f"offset={too_many_digits}", "offset")):
            with self.subTest(query=query[:30]):
                self.assertError(self.client.get(f"{URL}?{query}"), 400, "validation_error", field)
        largest_offset = self.client.get(f"{URL}?offset={2**63 - 1}")
        self.assertEqual((largest_offset.status_code, largest_offset.json["dreams"]), (200, []))
        for dream_id in (huge, str(2**63), too_many_digits, "0"):
            with self.subTest(dream_id=dream_id[:30]):
                self.assertError(self.client.get(f"{URL}/{dream_id}"), 404, "not_found")
                self.assertError(self.client.delete(f"{URL}/{dream_id}"), 404, "not_found")
                self.assertError(self.client.patch(f"{URL}/{dream_id}", json={"note": "x"}),
                                 404, "not_found")
                self.assertError(self.client.put(f"{URL}/{dream_id}/favorite"), 404, "not_found")
                self.assertError(self.client.delete(f"{URL}/{dream_id}/favorite"),
                                 404, "not_found")

    def test_get_dream_detail_includes_ai_results(self):
        self.log_in(self.alice.id)
        dream = self.create().json
        with self.db:
            add_interpretation(self.db, self.alice.id, dream["id"], "symbolic",
                               "The moon stands for intuition.", model="gemini-test")
            set_dream_symbols(self.db, self.alice.id, dream["id"],
                              [{"symbol": "moon", "meaning": "intuition"}])
            set_dream_emotions(self.db, self.alice.id, dream["id"],
                               [{"emotion": "calm", "score": 0.7}])
        response = self.client.get(f"{URL}/{dream['id']}")
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(set(body), DREAM_FIELDS | {"interpretations", "symbols", "emotions"})
        self.assertEqual(body["interpretations"][0]["style"], "symbolic")
        self.assertFalse(body["interpretations"][0]["is_outdated"])
        self.assertEqual(body["symbols"],
                         [{"symbol": "moon", "meaning": "intuition", "is_outdated": False}])
        self.assertEqual(body["emotions"], [{"emotion": "calm", "score": 0.7, "is_outdated": False}])

    def test_other_users_dreams_are_invisible(self):
        self.log_in(self.alice.id)
        dream_id = self.create().json["id"]
        self.log_in(self.bob.id)
        self.assertEqual(self.client.get(URL).json["dreams"], [])
        self.assertError(self.client.get(f"{URL}/{dream_id}"), 404, "not_found")
        self.assertError(self.client.delete(f"{URL}/{dream_id}"), 404, "not_found")
        self.assertError(self.client.patch(f"{URL}/{dream_id}", json={"content": "mine now"}),
                         404, "not_found")
        self.assertError(self.client.put(f"{URL}/{dream_id}/favorite"), 404, "not_found")
        self.assertEqual(self.client.get(f"{URL}/favorites").json["dreams"], [])
        self.log_in(self.alice.id)
        unchanged = self.client.get(f"{URL}/{dream_id}").json
        self.assertEqual((unchanged["content"], unchanged["is_favorite"]), ("I saw the moon", False))

    def test_delete_dream(self):
        self.log_in(self.alice.id)
        dream_id = self.create().json["id"]
        response = self.client.delete(f"{URL}/{dream_id}")
        self.assertEqual((response.status_code, response.data), (204, b""))
        self.assertError(self.client.delete(f"{URL}/{dream_id}"), 404, "not_found")
        self.assertError(self.client.get(f"{URL}/{dream_id}"), 404, "not_found")
        self.assertError(self.client.delete(f"{URL}/999"), 404, "not_found")


class DreamDetailsApiTests(ApiTestCase):
    """Dream type, wake mood, personal note, editing and favorites."""

    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.log_in(self.alice.id)
        self.dream = self.client.post(URL, json={"content": "I was chased by a dog"}).json

    def patch(self, body, dream_id=None):
        return self.client.patch(f"{URL}/{dream_id or self.dream['id']}", json=body)

    def test_create_with_optional_details(self):
        self.assertEqual((self.dream["dream_type"], self.dream["wake_mood"], self.dream["note"],
                          self.dream["is_favorite"], self.dream["updated_at"]),
                         (None, None, None, False, None))
        body = self.client.post(URL, json={"content": "I flew", "dream_type": "lucid",
                                           "wake_mood": "happy", "note": "Best dream ever",
                                           "is_favorite": True}).json
        self.assertEqual((body["dream_type"], body["wake_mood"], body["note"]),
                         ("lucid", "happy", "Best dream ever"))
        self.assertFalse(body["is_favorite"])  # favorites have their own endpoint

    def test_create_rejects_unknown_choices(self):
        for body, field in (({"dream_type": "daydream"}, "dream_type"),
                            ({"wake_mood": "hungry"}, "wake_mood"),
                            ({"note": "x" * 5001}, "note")):
            with self.subTest(field=field):
                response = self.client.post(URL, json={"content": "moon", **body})
                self.assertError(response, 400, "validation_error", field)

    def test_edit_dream(self):
        response = self.patch({"title": "The dog", "content": "A big dog chased me",
                               "dream_date": "2025-05-05", "dream_type": "nightmare",
                               "wake_mood": "scared"})
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(
            (body["title"], body["content"], body["dream_date"], body["dream_type"],
             body["wake_mood"]),
            ("The dog", "A big dog chased me", "2025-05-05", "nightmare", "scared"),
        )
        self.assertIsNotNone(body["updated_at"])
        self.assertEqual(self.client.get(f"{URL}/{self.dream['id']}").json["content"],
                         "A big dog chased me")

    def test_personal_note_add_edit_delete(self):
        self.assertEqual(self.patch({"note": "Maybe I am stressed"}).json["note"],
                         "Maybe I am stressed")
        self.assertEqual(self.patch({"note": "It was the neighbour's dog"}).json["note"],
                         "It was the neighbour's dog")
        self.assertIsNone(self.patch({"note": None}).json["note"])

    def test_edit_validation(self):
        cases = [({}, None), ({"user_id": 2}, "user_id"), ({"is_favorite": True}, "is_favorite"),
                 ({"content": ""}, "content"), ({"dream_date": None}, "dream_date"),
                 ({"dream_type": "scary"}, "dream_type"), ({"title": "t" * 121}, "title")]
        for body, field in cases:
            with self.subTest(body=body):
                self.assertError(self.patch(body), 400, "validation_error", field)
        self.assertError(self.client.patch(f"{URL}/{self.dream['id']}", json=["note"]),
                         400, "validation_error")
        self.assertIsNone(self.client.get(f"{URL}/{self.dream['id']}").json["updated_at"])

    def test_edit_marks_ai_results_outdated_only_when_content_changes(self):
        with self.db:
            add_interpretation(self.db, self.alice.id, self.dream["id"], "psychological",
                               "You feel pressure.")
            set_dream_symbols(self.db, self.alice.id, self.dream["id"], [{"symbol": "dog"}])
        self.patch({"wake_mood": "anxious", "note": "hmm"})
        detail = self.client.get(f"{URL}/{self.dream['id']}").json
        self.assertFalse(detail["interpretations"][0]["is_outdated"])
        self.patch({"content": "A small cat chased me"})
        detail = self.client.get(f"{URL}/{self.dream['id']}").json
        self.assertTrue(detail["interpretations"][0]["is_outdated"])
        self.assertTrue(detail["symbols"][0]["is_outdated"])

    def test_favorites(self):
        other = self.client.post(URL, json={"content": "Another dream"}).json
        url = f"{URL}/{self.dream['id']}/favorite"
        for _ in range(2):  # safe to repeat
            response = self.client.put(url)
            self.assertEqual((response.status_code, response.json["is_favorite"]), (200, True))
        favorites = self.client.get(f"{URL}/favorites").json
        self.assertEqual([d["id"] for d in favorites["dreams"]], [self.dream["id"]])
        self.assertEqual((favorites["total"], favorites["limit"], favorites["offset"]), (1, 20, 0))
        self.assertTrue(self.client.get(URL).json["dreams"][1]["is_favorite"])
        self.assertNotIn(other["id"], [d["id"] for d in favorites["dreams"]])

        response = self.client.delete(url)
        self.assertEqual((response.status_code, response.json["is_favorite"]), (200, False))
        self.assertIsNone(response.json["updated_at"])  # not counted as an edit
        self.assertEqual(self.client.get(f"{URL}/favorites").json["total"], 0)
        self.assertError(self.client.get(f"{URL}/favorites?limit=0"), 400, "validation_error",
                         "limit")

    def test_deleting_a_dream_removes_it_from_favorites(self):
        self.client.put(f"{URL}/{self.dream['id']}/favorite")
        self.client.delete(f"{URL}/{self.dream['id']}")
        self.assertEqual(self.client.get(f"{URL}/favorites").json["dreams"], [])


class ApiErrorFormatTests(ApiTestCase):
    def test_unknown_api_route_returns_json(self):
        self.assertError(self.client.get("/api/does-not-exist"), 404, "not_found")

    def test_wrong_method_returns_json_and_allow_header(self):
        response = self.client.put(f"{URL}/1")
        self.assertError(response, 405, "method_not_allowed")
        self.assertIn("DELETE", response.headers["Allow"])

    def test_non_api_pages_keep_html_errors(self):
        response = self.client.get("/no-such-page")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(response.is_json)
