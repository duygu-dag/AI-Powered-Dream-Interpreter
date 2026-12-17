import unittest
import tempfile
from pathlib import Path
from importlib.util import find_spec
from app.models import database, create_user

@unittest.skipUnless(find_spec("flask"), "Install Flask to run API tests")
class ApiTests(unittest.TestCase):
    def setUp(self):
        from app.__main__ import create_app
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "api.db"
        self.client = create_app(dict(TESTING=True, SECRET_KEY="test", DATABASE=path)).test_client()
        with database(path) as db:
            for name in ("one", "two"):
                create_user(db, name, name+"@example.org", "test-hash")

    def test_login_required(self):
        self.assertEqual(self.client.get("/api/dreams").status_code, 401)

    def test_journal(self):
        url = "/api/dreams"
        with self.client.session_transaction() as s:
            s["user_id"] = 1
        self.assertEqual(self.client.post(url, json={}).status_code, 400)
        result = self.client.post(url, json={"content":"moon", "user_id":2})
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json["user_id"], 1)
        target = url + "/" + str(result.json["id"])
        with self.client.session_transaction() as s:
            s["user_id"] = 2
        self.assertEqual(self.client.get(url).json, [])
        self.assertEqual(self.client.delete(target).status_code, 404)
        with self.client.session_transaction() as s:
            s["user_id"] = 1
        self.assertEqual(self.client.delete(target).status_code, 204)
