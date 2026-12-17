import sqlite3
import tempfile
import unittest
from pathlib import Path
from app.models import initialize, database, create_user, save_dream, list_dreams, delete_dream

class DatabaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        initialize(self.path)
        with database(self.path) as db:
            self.a = create_user(db, "one", "one@example.org", "test-hash").id
            self.b = create_user(db, "two", "two@example.org", "test-hash").id

    def test_persistence(self):
        with database(self.path) as db:
            first = save_dream(db, self.a, "Ankara'da uçtum", emotion="joy")
            second = save_dream(db, self.a, "🌙")
        initialize(self.path)
        with database(self.path) as db:
            self.assertEqual(list_dreams(db, self.a), [second, first])

    def test_ownership(self):
        with database(self.path) as db:
            dream = save_dream(db, self.a, "sea")
            self.assertEqual(list_dreams(db, self.b), [])
            self.assertFalse(delete_dream(db, self.b, dream.id))
            self.assertEqual(list_dreams(db, self.a), [dream])

    def test_delete(self):
        with database(self.path) as db:
            dream = save_dream(db, self.a, "sea")
            self.assertTrue(delete_dream(db, self.a, dream.id))
        with database(self.path) as db:
            self.assertEqual(list_dreams(db, self.a), [])

    def test_invalid_input(self):
        with database(self.path) as db:
            for value in (None, "  ", "a"*10001):
                with self.assertRaises(ValueError):
                    save_dream(db, self.a, value)

    def test_unknown_owner(self):
        with self.assertRaises(sqlite3.IntegrityError), database(self.path) as db:
            save_dream(db, 999, "moon")

    def test_duplicate_email(self):
        with self.assertRaises(sqlite3.IntegrityError), database(self.path) as db:
            create_user(db, "other", "ONE@example.org", "test-hash")
