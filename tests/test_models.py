"""Tests for the data-access functions in app/models.py."""
import sqlite3
from dataclasses import asdict, replace
from datetime import date, timedelta

from app.db import connect
from app.models import (
    DREAM_TYPES,
    WAKE_MOODS,
    DreamEmotion,
    DreamSymbol,
    DuplicateUserError,
    ValidationError,
    add_interpretation,
    count_dreams,
    create_user,
    delete_dream,
    delete_user,
    get_dream,
    get_password_hash,
    get_user_by_email,
    get_user_by_id,
    get_user_by_username,
    list_dream_emotions,
    list_dream_symbols,
    list_dreams,
    list_interpretations,
    save_dream,
    set_dream_emotions,
    set_dream_symbols,
    set_favorite,
    update_dream,
    update_password_hash,
    update_user,
)
from tests.base import DatabaseTestCase

ISO_UTC = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"


class UserModelTests(DatabaseTestCase):
    def test_create_user_normalizes_input(self):
        with self.db:
            user = create_user(self.db, "  Çağla_99 ", " CAGLA@Example.TEST ", "hash")
        self.assertEqual(user.username, "Çağla_99")
        self.assertEqual(user.email, "cagla@example.test")
        self.assertRegex(user.created_at, ISO_UTC)

    def test_user_object_never_contains_the_password_hash(self):
        user = self.make_user()
        self.assertNotIn("password_hash", asdict(user))

    def test_create_user_rejects_invalid_input(self):
        cases = [
            ({"username": None}, "username"),
            ({"username": "ab"}, "username"),
            ({"username": "has space"}, "username"),
            ({"username": "x" * 31}, "username"),
            ({"email": None}, "email"),
            ({"email": "not-an-email"}, "email"),
            ({"email": "a@b"}, "email"),
            ({"password_hash": ""}, "password"),
        ]
        for override, field in cases:
            values = {"username": "alice", "email": "alice@example.test",
                      "password_hash": "hash", **override}
            with self.subTest(override=override):
                with self.assertRaises(ValidationError) as caught:
                    create_user(self.db, **values)
                self.assertEqual(caught.exception.field, field)
        self.assertEqual(self.count_rows("users"), 0)

    def test_duplicates_are_detected_case_insensitively(self):
        self.make_user("alice")
        cases = [("ALICE", "other@example.test", "username"),
                 ("other", "Alice@Example.Test", "email")]
        for username, email, field in cases:
            with self.subTest(field=field):
                with self.assertRaises(DuplicateUserError) as caught, self.db:
                    create_user(self.db, username, email, "hash")
                self.assertEqual(caught.exception.field, field)

    def test_lookup_functions(self):
        alice = self.make_user("alice")
        self.assertEqual(get_user_by_id(self.db, alice.id), alice)
        self.assertEqual(get_user_by_username(self.db, " ALICE "), alice)
        self.assertEqual(get_user_by_email(self.db, "Alice@Example.test"), alice)
        self.assertEqual(get_password_hash(self.db, alice.id), "test-password-hash")
        self.assertIsNone(get_user_by_id(self.db, 999))
        self.assertIsNone(get_user_by_username(self.db, "nobody"))
        self.assertIsNone(get_user_by_email(self.db, None))
        self.assertIsNone(get_password_hash(self.db, 999))

    def test_update_user(self):
        alice = self.make_user("alice")
        self.make_user("bob")
        with self.db:
            updated = update_user(self.db, alice.id, username="alice2", email="new@example.test")
        self.assertEqual((updated.username, updated.email), ("alice2", "new@example.test"))

        # The e-mail is taken, so the whole update (username included) is rolled back.
        with self.assertRaises(DuplicateUserError), self.db:
            update_user(self.db, alice.id, username="alice3", email="bob@example.test")
        self.assertEqual(get_user_by_id(self.db, alice.id).username, "alice2")
        self.assertIsNone(update_user(self.db, 999, username="ghost"))

    def test_update_password_hash_and_delete_user(self):
        alice = self.make_user()
        with self.db:
            self.assertTrue(update_password_hash(self.db, alice.id, "new-hash"))
            self.assertFalse(update_password_hash(self.db, 999, "new-hash"))
        self.assertEqual(get_password_hash(self.db, alice.id), "new-hash")
        with self.assertRaises(ValidationError):
            update_password_hash(self.db, alice.id, "")
        with self.db:
            self.assertTrue(delete_user(self.db, alice.id))
            self.assertFalse(delete_user(self.db, alice.id))
        self.assertIsNone(get_user_by_id(self.db, alice.id))


class DreamModelTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")

    def save(self, user, content="I saw the moon", **fields):
        with self.db:
            return save_dream(self.db, user.id, content, **fields)

    def test_save_dream_stores_clean_values(self):
        dream = self.save(self.alice, "  Ankara'da uçtum 🌙  ", title="   ")
        self.assertEqual(dream.content, "Ankara'da uçtum 🌙")
        self.assertIsNone(dream.title)
        self.assertEqual(dream.user_id, self.alice.id)
        self.assertEqual(dream.dream_date, date.today().isoformat())
        self.assertRegex(dream.created_at, ISO_UTC)

    def test_content_length_limits(self):
        self.assertEqual(len(self.save(self.alice, "x").content), 1)
        self.assertEqual(len(self.save(self.alice, "x" * 10_000).content), 10_000)
        for value in (None, "", "  \n\t ", "x" * 10_001, 42):
            with self.subTest(value=repr(value)[:20]):
                with self.assertRaises(ValidationError) as caught:
                    save_dream(self.db, self.alice.id, value)
                self.assertEqual(caught.exception.field, "content")

    def test_title_and_date_validation(self):
        dream = self.save(self.alice, title=" Flight ", dream_date="2025-01-05")
        self.assertEqual((dream.title, dream.dream_date), ("Flight", "2025-01-05"))
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for value in ("2025-02-30", "18.12.2025", "yesterday", 20251218, tomorrow):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError) as caught:
                    save_dream(self.db, self.alice.id, "moon", dream_date=value)
                self.assertEqual(caught.exception.field, "dream_date")
        with self.assertRaises(ValidationError):
            save_dream(self.db, self.alice.id, "moon", title="t" * 121)

    def test_unknown_owner_is_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            save_dream(self.db, 999, "moon")

    def test_get_dream_only_for_its_owner(self):
        dream = self.save(self.alice)
        self.assertEqual(get_dream(self.db, self.alice.id, dream.id), dream)
        self.assertIsNone(get_dream(self.db, self.bob.id, dream.id))
        self.assertIsNone(get_dream(self.db, self.alice.id, 999))

    def test_list_dreams_order_and_isolation(self):
        old = self.save(self.alice, "old dream", dream_date="2025-01-01")
        first = self.save(self.alice, "first today")
        second = self.save(self.alice, "second today")
        self.save(self.bob, "bob's dream")
        self.assertEqual(list_dreams(self.db, self.alice.id), [second, first, old])

    def test_list_dreams_pagination(self):
        newest_first = [self.save(self.alice, f"dream {n}") for n in range(5)][::-1]
        self.assertEqual(list_dreams(self.db, self.alice.id, limit=2), newest_first[:2])
        self.assertEqual(list_dreams(self.db, self.alice.id, limit=2, offset=4), newest_first[4:])
        for limit, offset in ((0, 0), (101, 0), ("5", 0), (True, 0), (5, -1), (5, 2**63)):
            with self.subTest(limit=limit, offset=offset), self.assertRaises(ValidationError):
                list_dreams(self.db, self.alice.id, limit=limit, offset=offset)
        self.assertEqual(list_dreams(self.db, self.alice.id, limit=5, offset=2**63 - 1), [])

    def test_invalid_ids_behave_like_missing_ones(self):
        # Ids must be whole numbers from 1 to 2**63 - 1 (SQLite's INTEGER range).
        # Anything else can never exist, so it is treated like a missing id and
        # is never coerced (True or "1" must not mean user 1).
        dream = self.save(self.alice)
        for bad_id in (0, -1, 2**63, 10**20, True, "1", None):
            with self.subTest(bad_id=bad_id):
                self.assertIsNone(get_user_by_id(self.db, bad_id))
                self.assertIsNone(get_password_hash(self.db, bad_id))
                self.assertIsNone(update_user(self.db, bad_id, username="ghost"))
                self.assertFalse(update_password_hash(self.db, bad_id, "hash"))
                self.assertFalse(delete_user(self.db, bad_id))
                self.assertIsNone(get_dream(self.db, self.alice.id, bad_id))
                self.assertIsNone(get_dream(self.db, bad_id, dream.id))
                self.assertFalse(delete_dream(self.db, self.alice.id, bad_id))
                self.assertEqual(list_dreams(self.db, bad_id), [])
                self.assertIsNone(add_interpretation(self.db, self.alice.id, bad_id, "symbolic", "x"))
                self.assertIsNone(set_dream_symbols(self.db, self.alice.id, bad_id, []))
                self.assertIsNone(set_dream_emotions(self.db, self.alice.id, bad_id, []))
                self.assertEqual(list_interpretations(self.db, self.alice.id, bad_id), [])
                self.assertEqual(list_dream_symbols(self.db, self.alice.id, bad_id), [])
                self.assertEqual(list_dream_emotions(self.db, self.alice.id, bad_id), [])
                self.assertIsNone(update_dream(self.db, self.alice.id, bad_id, {"note": "x"}))
                self.assertIsNone(set_favorite(self.db, self.alice.id, bad_id, True))
                self.assertEqual(count_dreams(self.db, bad_id), 0)
                with self.assertRaises(sqlite3.IntegrityError):
                    save_dream(self.db, bad_id, "moon")
        self.assertIsNone(get_dream(self.db, self.alice.id, 2**63 - 1))  # largest id: no error
        self.assertEqual(get_user_by_id(self.db, self.alice.id), self.alice)  # nothing changed
        self.assertEqual(list_dreams(self.db, self.alice.id), [dream])

    def test_delete_dream(self):
        dream = self.save(self.alice)
        with self.db:
            self.assertFalse(delete_dream(self.db, self.bob.id, dream.id))
        self.assertIsNotNone(get_dream(self.db, self.alice.id, dream.id))
        with self.db:
            self.assertTrue(delete_dream(self.db, self.alice.id, dream.id))
            self.assertFalse(delete_dream(self.db, self.alice.id, dream.id))
        self.assertIsNone(get_dream(self.db, self.alice.id, dream.id))

    def test_saved_dreams_survive_a_new_connection(self):
        dream = self.save(self.alice)
        other = connect(self.db_path)
        self.addCleanup(other.close)
        self.assertEqual(list_dreams(other, self.alice.id), [dream])


class AiResultModelTests(DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")
        with self.db:
            self.dream = save_dream(self.db, self.alice.id, "A snake swam in the water")

    def test_add_and_list_interpretations(self):
        with self.db:
            first = add_interpretation(self.db, self.alice.id, self.dream.id, " Psychological ",
                                       "You are facing a hidden fear.", model="gemini-test")
            second = add_interpretation(self.db, self.alice.id, self.dream.id, "Jungian",
                                        "A style that is not in the suggested list.")
        self.assertEqual(first.style, "psychological")
        self.assertEqual(first.model, "gemini-test")
        self.assertEqual(second.style, "jungian")  # styles are not restricted to a fixed list
        self.assertRegex(first.created_at, ISO_UTC)
        self.assertEqual(list_interpretations(self.db, self.alice.id, self.dream.id), [second, first])

    def test_interpretation_validation(self):
        for style, content in ((None, "text"), ("  ", "text"), ("x" * 51, "text"), ("symbolic", " ")):
            with self.subTest(style=style, content=content), self.assertRaises(ValidationError):
                add_interpretation(self.db, self.alice.id, self.dream.id, style, content)

    def test_set_symbols_replaces_and_merges_duplicates(self):
        with self.db:
            set_dream_symbols(self.db, self.alice.id, self.dream.id,
                              [{"symbol": "Water"}, {"symbol": "snake", "meaning": "fear"}])
            stored = set_dream_symbols(self.db, self.alice.id, self.dream.id, [
                {"symbol": " Flying  Snake ", "meaning": "change"},
                {"symbol": "flying snake", "meaning": "latest value wins"},
            ])
        self.assertEqual(stored, [DreamSymbol("flying snake", "latest value wins")])
        self.assertEqual(list_dream_symbols(self.db, self.alice.id, self.dream.id), stored)
        for bad in ([{"symbol": ""}], [{"meaning": "no name"}], ["water"], "water"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                set_dream_symbols(self.db, self.alice.id, self.dream.id, bad)

    def test_set_emotions_orders_by_score(self):
        with self.db:
            stored = set_dream_emotions(self.db, self.alice.id, self.dream.id, [
                {"emotion": "Fear", "score": 0.8},
                {"emotion": "nostalgia"},          # not a suggested category: still allowed
                {"emotion": "joy", "score": 1},
            ])
        self.assertEqual(stored, [DreamEmotion("joy", 1.0), DreamEmotion("fear", 0.8),
                                  DreamEmotion("nostalgia", None)])
        for bad in ([{"emotion": "joy", "score": 1.5}], [{"emotion": "joy", "score": "high"}],
                    [{"emotion": "joy", "score": True}], [{"emotion": ""}], "joy"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                set_dream_emotions(self.db, self.alice.id, self.dream.id, bad)

    def test_other_users_cannot_read_or_write_ai_results(self):
        with self.db:
            add_interpretation(self.db, self.alice.id, self.dream.id, "symbolic", "Water: emotions.")
            set_dream_symbols(self.db, self.alice.id, self.dream.id, [{"symbol": "water"}])
            set_dream_emotions(self.db, self.alice.id, self.dream.id, [{"emotion": "calm"}])
            self.assertIsNone(add_interpretation(self.db, self.bob.id, self.dream.id, "symbolic", "x"))
            self.assertIsNone(set_dream_symbols(self.db, self.bob.id, self.dream.id, []))
            self.assertIsNone(set_dream_emotions(self.db, self.bob.id, self.dream.id, []))
        self.assertEqual(list_interpretations(self.db, self.bob.id, self.dream.id), [])
        self.assertEqual(list_dream_symbols(self.db, self.bob.id, self.dream.id), [])
        self.assertEqual(list_dream_emotions(self.db, self.bob.id, self.dream.id), [])
        # Alice's results were not changed by Bob's attempts.
        self.assertEqual(len(list_interpretations(self.db, self.alice.id, self.dream.id)), 1)
        self.assertEqual(len(list_dream_symbols(self.db, self.alice.id, self.dream.id)), 1)
        self.assertEqual(len(list_dream_emotions(self.db, self.alice.id, self.dream.id)), 1)

    def test_deleting_a_dream_removes_its_ai_results(self):
        with self.db:
            add_interpretation(self.db, self.alice.id, self.dream.id, "symbolic", "Water: emotions.")
            set_dream_symbols(self.db, self.alice.id, self.dream.id, [{"symbol": "water"}])
            set_dream_emotions(self.db, self.alice.id, self.dream.id, [{"emotion": "calm"}])
            delete_dream(self.db, self.alice.id, self.dream.id)
        for table in ("interpretations", "dream_symbols", "dream_emotions"):
            self.assertEqual(self.count_rows(table), 0, table)


class DreamDetailsModelTests(DatabaseTestCase):
    """Dream type, wake mood, note, favorites and editing (schema version 2)."""

    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")
        with self.db:
            self.dream = save_dream(self.db, self.alice.id, "A snake swam in the water")

    def edit(self, user, changes, dream_id=None):
        with self.db:
            return update_dream(self.db, user.id, dream_id or self.dream.id, changes)

    def test_new_fields_are_optional_and_normalized(self):
        dream = self.dream
        self.assertEqual((dream.dream_type, dream.wake_mood, dream.note, dream.is_favorite,
                          dream.updated_at), (None, None, None, False, None))
        with self.db:
            dream = save_dream(self.db, self.alice.id, "I knew I was dreaming",
                               dream_type=" Lucid ", wake_mood="PEACEFUL", note="  Felt calm.  ")
        self.assertEqual((dream.dream_type, dream.wake_mood, dream.note),
                         ("lucid", "peaceful", "Felt calm."))

    def test_every_listed_choice_is_accepted(self):
        for dream_type in DREAM_TYPES:
            with self.subTest(dream_type=dream_type):
                dream = save_dream(self.db, self.alice.id, "moon", dream_type=dream_type)
                self.assertEqual(dream.dream_type, dream_type)
        for wake_mood in WAKE_MOODS:
            with self.subTest(wake_mood=wake_mood):
                dream = save_dream(self.db, self.alice.id, "moon", wake_mood=wake_mood)
                self.assertEqual(dream.wake_mood, wake_mood)

    def test_invalid_type_mood_and_note_are_rejected(self):
        cases = [({"dream_type": "daydream"}, "dream_type"), ({"dream_type": 1}, "dream_type"),
                 ({"wake_mood": "hungry"}, "wake_mood"), ({"note": "x" * 5001}, "note")]
        for extra, field in cases:
            with self.subTest(extra=str(extra)[:30]):
                with self.assertRaises(ValidationError) as caught:
                    save_dream(self.db, self.alice.id, "moon", **extra)
                self.assertEqual(caught.exception.field, field)

    def test_update_dream_changes_fields_and_sets_updated_at(self):
        updated = self.edit(self.alice, {
            "title": "Snake", "dream_date": "2025-03-01", "dream_type": "nightmare",
            "wake_mood": "scared", "note": "Maybe stress at work.",
        })
        self.assertEqual(
            (updated.title, updated.dream_date, updated.dream_type, updated.wake_mood, updated.note),
            ("Snake", "2025-03-01", "nightmare", "scared", "Maybe stress at work."),
        )
        self.assertRegex(updated.updated_at, ISO_UTC)
        self.assertEqual((updated.content, updated.created_at),
                         (self.dream.content, self.dream.created_at))

    def test_note_can_be_added_changed_and_deleted(self):
        self.assertEqual(self.edit(self.alice, {"note": "First thought"}).note, "First thought")
        self.assertEqual(self.edit(self.alice, {"note": "Second thought"}).note, "Second thought")
        self.assertIsNone(self.edit(self.alice, {"note": None}).note)

    def test_optional_fields_can_be_cleared_but_required_ones_cannot(self):
        self.edit(self.alice, {"title": "T", "dream_type": "normal", "wake_mood": "happy"})
        cleared = self.edit(self.alice, {"title": None, "dream_type": "", "wake_mood": None})
        self.assertEqual((cleared.title, cleared.dream_type, cleared.wake_mood), (None, None, None))
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        cases = [({"content": None}, "content"), ({"content": "  "}, "content"),
                 ({"dream_date": None}, "dream_date"), ({"dream_date": tomorrow}, "dream_date")]
        for changes, field in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(ValidationError) as caught:
                    self.edit(self.alice, changes)
                self.assertEqual(caught.exception.field, field)

    def test_only_editable_fields_are_accepted(self):
        for name, value in (("user_id", self.bob.id), ("is_favorite", True), ("id", 99),
                            ("created_at", "2000-01-01T00:00:00Z"), ("updated_at", None)):
            with self.subTest(field=name):
                with self.assertRaises(ValidationError) as caught:
                    self.edit(self.alice, {name: value})
                self.assertEqual(caught.exception.field, name)
        for changes in ({}, None, ["content"]):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.edit(self.alice, changes)
        self.assertEqual(get_dream(self.db, self.alice.id, self.dream.id), self.dream)

    def test_unchanged_values_are_not_an_edit(self):
        same = self.edit(self.alice, {"content": "  A snake swam in the water ", "title": None})
        self.assertIsNone(same.updated_at)

    def test_other_users_cannot_edit(self):
        self.assertIsNone(self.edit(self.bob, {"content": "Changed by someone else"}))
        self.assertIsNone(self.edit(self.alice, {"content": "x"}, dream_id=999))
        self.assertEqual(get_dream(self.db, self.alice.id, self.dream.id), self.dream)

    def test_content_change_marks_ai_results_outdated(self):
        with self.db:
            old = add_interpretation(self.db, self.alice.id, self.dream.id, "symbolic",
                                     "Water stands for emotions.")
            set_dream_symbols(self.db, self.alice.id, self.dream.id, [{"symbol": "water"}])
            set_dream_emotions(self.db, self.alice.id, self.dream.id, [{"emotion": "calm"}])
        self.edit(self.alice, {"title": "Only the title changes"})
        self.assertFalse(list_interpretations(self.db, self.alice.id, self.dream.id)[0].is_outdated)

        self.edit(self.alice, {"content": "A snake swam in a river"})
        self.assertEqual(list_interpretations(self.db, self.alice.id, self.dream.id),
                         [replace(old, is_outdated=True)])
        self.assertEqual(list_dream_symbols(self.db, self.alice.id, self.dream.id),
                         [DreamSymbol("water", None, is_outdated=True)])
        self.assertEqual(list_dream_emotions(self.db, self.alice.id, self.dream.id),
                         [DreamEmotion("calm", None, is_outdated=True)])

        with self.db:  # a new analysis is current again
            new = add_interpretation(self.db, self.alice.id, self.dream.id, "symbolic",
                                     "A river stands for change.")
            symbols = set_dream_symbols(self.db, self.alice.id, self.dream.id, [{"symbol": "river"}])
        self.assertFalse(new.is_outdated)
        self.assertEqual(symbols, [DreamSymbol("river", None)])

    def test_favorites(self):
        with self.db:
            save_dream(self.db, self.alice.id, "A second dream")
            favorite = set_favorite(self.db, self.alice.id, self.dream.id, True)
            self.assertEqual(set_favorite(self.db, self.alice.id, self.dream.id, True), favorite)
        self.assertTrue(favorite.is_favorite)
        self.assertIsNone(favorite.updated_at)  # marking a favorite is not an edit
        self.assertEqual(list_dreams(self.db, self.alice.id, favorites_only=True), [favorite])
        self.assertEqual(count_dreams(self.db, self.alice.id, favorites_only=True), 1)
        self.assertEqual(count_dreams(self.db, self.alice.id), 2)
        with self.db:
            removed = set_favorite(self.db, self.alice.id, self.dream.id, False)
        self.assertFalse(removed.is_favorite)
        self.assertEqual(list_dreams(self.db, self.alice.id, favorites_only=True), [])

    def test_favorites_are_private_and_validated(self):
        with self.db:
            self.assertIsNone(set_favorite(self.db, self.bob.id, self.dream.id, True))
        self.assertFalse(get_dream(self.db, self.alice.id, self.dream.id).is_favorite)
        self.assertEqual(list_dreams(self.db, self.bob.id, favorites_only=True), [])
        self.assertEqual(count_dreams(self.db, self.bob.id), 0)
        for value in (1, "true", None):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                set_favorite(self.db, self.alice.id, self.dream.id, value)
