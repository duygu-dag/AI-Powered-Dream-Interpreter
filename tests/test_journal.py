"""Tests for the dream journal: search and filters in list_dreams() / count_dreams()
and in GET /api/dreams. Only invented users and dreams are used.
"""
from itertools import product

from app.models import (
    MAX_PAGE_SIZE,
    ValidationError,
    count_dreams,
    list_dreams,
    save_dream,
    set_favorite,
)
from tests.base import ApiTestCase, DatabaseTestCase


class JournalData:
    """Creates the same small journal for alice (and one dream for bob)."""

    def create_journal(self):
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")
        with self.db:
            add = save_dream
            self.flying = add(self.db, self.alice.id, "I was flying over the sea.",
                              title="Flight", dream_date="2026-12-01",
                              dream_type="lucid", wake_mood="happy")
            self.chase = add(self.db, self.alice.id, "Something chased me in a dark forest.",
                             title="The chase", dream_date="2026-12-05",
                             dream_type="nightmare", wake_mood="scared")
            self.exam = add(self.db, self.alice.id, "An exam I did not study for. Again.",
                            dream_date="2026-11-20", dream_type="recurring",
                            wake_mood="anxious")
            self.sea = add(self.db, self.alice.id, "A quiet walk by the SEA at night.",
                           title="Night walk", dream_date="2026-12-10",
                           wake_mood="peaceful")
            self.percent = add(self.db, self.alice.id, "My score was 100% and file_name.txt.",
                               dream_date="2026-10-01", dream_type="normal")
            self.bobs = add(self.db, self.bob.id, "Bob also flew over the sea.",
                            title="Flight", dream_date="2026-12-01",
                            dream_type="lucid", wake_mood="happy")
            set_favorite(self.db, self.alice.id, self.flying.id, True)
            set_favorite(self.db, self.alice.id, self.sea.id, True)
            set_favorite(self.db, self.bob.id, self.bobs.id, True)
        for name in ("flying", "chase", "exam", "sea", "percent", "bobs"):
            setattr(self, name, getattr(self, name).id)  # keep just the ids

    def ids(self, dreams):
        return [dream.id if hasattr(dream, "id") else dream["id"] for dream in dreams]


class JournalModelTests(JournalData, DatabaseTestCase):
    def setUp(self):
        super().setUp()
        self.create_journal()

    def find(self, **filters):
        return self.ids(list_dreams(self.db, self.alice.id, limit=MAX_PAGE_SIZE, **filters))

    def test_without_filters_nothing_changes(self):
        self.assertEqual(self.find(), [self.sea, self.chase, self.flying, self.exam, self.percent])
        self.assertEqual(count_dreams(self.db, self.alice.id), 5)

    def test_search_in_title_and_content(self):
        self.assertEqual(self.find(search="sea"), [self.sea, self.flying])      # content
        self.assertEqual(self.find(search="chase"), [self.chase])               # title + content
        self.assertEqual(self.find(search="night walk"), [self.sea])            # title only
        self.assertEqual(self.find(search="  FLIGHT "), [self.flying])          # trimmed, any case
        self.assertEqual(self.find(search="dragon"), [])

    def test_search_wildcards_match_literally(self):
        self.assertEqual(self.find(search="%"), [self.percent])
        self.assertEqual(self.find(search="_"), [self.percent])
        self.assertEqual(self.find(search="100%"), [self.percent])
        self.assertEqual(self.find(search="file_name"), [self.percent])
        self.assertEqual(self.find(search="\\"), [])

    def test_search_text_is_never_sql(self):
        self.assertEqual(self.find(search="' OR 1=1 --"), [])
        self.assertEqual(self.find(search="\" OR \"\"=\""), [])
        self.assertEqual(self.count_rows("dreams"), 6)

    def test_date_range_is_inclusive(self):
        self.assertEqual(self.find(date_from="2026-12-01"), [self.sea, self.chase, self.flying])
        self.assertEqual(self.find(date_to="2026-11-20"), [self.exam, self.percent])
        self.assertEqual(self.find(date_from="2026-12-01", date_to="2026-12-05"),
                         [self.chase, self.flying])
        self.assertEqual(self.find(date_from="2026-12-05", date_to="2026-12-05"), [self.chase])
        self.assertEqual(self.find(date_from="2030-01-01"), [])  # future dates are fine

    def test_type_mood_and_favorites(self):
        self.assertEqual(self.find(dream_type="nightmare"), [self.chase])
        self.assertEqual(self.find(dream_type=" LUCID "), [self.flying])
        self.assertEqual(self.find(wake_mood="peaceful"), [self.sea])
        self.assertEqual(self.find(wake_mood="confused"), [])
        self.assertEqual(self.find(favorites_only=True), [self.sea, self.flying])

    def test_filters_combine_with_and(self):
        self.assertEqual(self.find(search="sea", favorites_only=True), [self.sea, self.flying])
        self.assertEqual(self.find(search="sea", wake_mood="happy"), [self.flying])
        self.assertEqual(self.find(search="sea", date_to="2026-12-05"), [self.flying])
        self.assertEqual(self.find(dream_type="nightmare", favorites_only=True), [])

    def test_empty_values_mean_no_filter(self):
        everything = self.find()
        self.assertEqual(self.find(search="", date_from="", date_to="",
                                   dream_type="", wake_mood=""), everything)
        self.assertEqual(self.find(search="   ", dream_type=None, wake_mood=None), everything)

    def test_other_users_dreams_never_match(self):
        self.assertNotIn(self.bobs, self.find(search="flew"))
        self.assertEqual(self.find(search="Bob"), [])
        self.assertEqual(self.ids(list_dreams(self.db, self.bob.id, search="sea")), [self.bobs])
        self.assertEqual(count_dreams(self.db, self.bob.id, favorites_only=True), 1)

    def test_invalid_filters_raise_validation_errors(self):
        cases = [
            ({"search": "x" * 101}, "search"), ({"search": 5}, "search"),
            ({"date_from": "01.12.2026"}, "date_from"), ({"date_from": "2026-02-30"}, "date_from"),
            ({"date_to": 20261201}, "date_to"),
            ({"date_from": "2026-12-10", "date_to": "2026-12-01"}, "date_to"),
            ({"dream_type": "scary"}, "dream_type"), ({"wake_mood": "angry"}, "wake_mood"),
            ({"favorites_only": "yes"}, "favorites_only"),
        ]
        for filters, field in cases:
            for function in (list_dreams, count_dreams):
                with self.subTest(function=function.__name__, filters=filters):
                    with self.assertRaises(ValidationError) as context:
                        function(self.db, self.alice.id, **filters)
                    self.assertEqual(context.exception.field, field)

    def test_unknown_filter_names_are_programming_errors(self):
        with self.assertRaises(TypeError):
            list_dreams(self.db, self.alice.id, colour="blue")
        with self.assertRaises(TypeError):
            count_dreams(self.db, self.alice.id, colour="blue")

    def test_list_and_count_always_agree(self):
        """Every combination of filters: the total equals the number of listed dreams."""
        options = {
            "search": [None, "sea", "a", "100%", "nothing-matches"],
            "date_from": [None, "2026-12-01"],
            "date_to": [None, "2026-12-05"],
            "dream_type": [None, "lucid", "nightmare"],
            "wake_mood": [None, "happy", "peaceful"],
            "favorites_only": [False, True],
        }
        for user in (self.alice, self.bob):
            for values in product(*options.values()):
                filters = dict(zip(options, values))
                with self.subTest(user=user.username, **filters):
                    listed = list_dreams(self.db, user.id, limit=MAX_PAGE_SIZE, **filters)
                    self.assertEqual(count_dreams(self.db, user.id, **filters), len(listed))
                    self.assertTrue(all(dream.user_id == user.id for dream in listed))

    def test_pagination_works_on_filtered_results(self):
        with self.db:
            for day in range(1, 26):
                save_dream(self.db, self.alice.id, f"Ocean dream number {day}",
                           dream_date=f"2025-01-{day:02d}", wake_mood="confused")
        filters = {"search": "ocean", "wake_mood": "confused"}
        self.assertEqual(count_dreams(self.db, self.alice.id, **filters), 25)
        first = list_dreams(self.db, self.alice.id, limit=10, **filters)
        last = list_dreams(self.db, self.alice.id, limit=10, offset=20, **filters)
        self.assertEqual(len(first), 10)
        self.assertEqual(first[0].dream_date, "2025-01-25")
        self.assertEqual([dream.dream_date for dream in last],
                         [f"2025-01-{day:02d}" for day in range(5, 0, -1)])


class JournalApiTests(JournalData, ApiTestCase):
    def setUp(self):
        super().setUp()
        self.create_journal()
        self.log_in(self.alice.id)

    def get(self, path="/api/dreams", **params):
        return self.client.get(path, query_string=params)

    def found(self, path="/api/dreams", **params):
        response = self.get(path, **params)
        self.assertEqual(response.status_code, 200, response.data)
        return self.ids(response.json["dreams"]), response.json["total"]

    def test_response_shape_is_unchanged(self):
        response = self.get(search="sea", limit=1)
        self.assertEqual(set(response.json), {"dreams", "total", "limit", "offset"})
        self.assertEqual(len(response.json["dreams"]), 1)
        self.assertEqual(response.json["total"], 2)  # total counts all matches, not the page

    def test_each_filter(self):
        self.assertEqual(self.found(search="sea"), ([self.sea, self.flying], 2))
        self.assertEqual(self.found(date_from="2026-12-01", date_to="2026-12-05"),
                         ([self.chase, self.flying], 2))
        self.assertEqual(self.found(dream_type="nightmare"), ([self.chase], 1))
        self.assertEqual(self.found(wake_mood="anxious"), ([self.exam], 1))
        self.assertEqual(self.found(favorites_only="true"), ([self.sea, self.flying], 2))

    def test_filters_combine(self):
        self.assertEqual(self.found(search="sea", wake_mood="happy", favorites_only="1"),
                         ([self.flying], 1))
        self.assertEqual(self.found(search="sea", dream_type="nightmare"), ([], 0))

    def test_favorites_endpoint_accepts_the_same_filters(self):
        self.assertEqual(self.found("/api/dreams/favorites"), ([self.sea, self.flying], 2))
        self.assertEqual(self.found("/api/dreams/favorites", search="night"), ([self.sea], 1))
        self.assertEqual(self.found("/api/dreams/favorites", favorites_only="false"),
                         ([self.sea, self.flying], 2))  # stays favorites only

    def test_favorites_only_values(self):
        everything = self.found()
        for value in ("", "false", "0", "FALSE"):
            with self.subTest(value=value):
                self.assertEqual(self.found(favorites_only=value), everything)
        for value in ("true", "1", "True"):
            with self.subTest(value=value):
                self.assertEqual(self.found(favorites_only=value)[1], 2)

    def test_empty_parameters_mean_no_filter(self):
        self.assertEqual(self.found(search="", date_from="", date_to="", dream_type="",
                                    wake_mood="", favorites_only=""), self.found())

    def test_filters_with_pagination(self):
        dreams, total = self.found(date_from="2026-11-01", limit=2, offset=2)
        self.assertEqual((dreams, total), ([self.flying, self.exam], 4))

    def test_invalid_filters_give_field_errors(self):
        cases = [({"search": "x" * 101}, "search"), ({"date_from": "yesterday"}, "date_from"),
                 ({"date_to": "2026-13-01"}, "date_to"),
                 ({"date_from": "2026-12-10", "date_to": "2026-12-01"}, "date_to"),
                 ({"dream_type": "scary"}, "dream_type"), ({"wake_mood": "angry"}, "wake_mood"),
                 ({"favorites_only": "maybe"}, "favorites_only")]
        for params, field in cases:
            for path in ("/api/dreams", "/api/dreams/favorites"):
                with self.subTest(path=path, params=params):
                    self.assertError(self.get(path, **params), 400, "validation_error", field)

    def test_search_never_shows_other_users_dreams(self):
        self.assertEqual(self.found(search="Bob"), ([], 0))
        self.assertEqual(self.found(search="flew"), ([], 0))
        self.log_in(self.bob.id)
        self.assertEqual(self.found(search="sea"), ([self.bobs], 1))

    def test_user_id_in_the_query_is_ignored(self):
        self.assertEqual(self.found(user_id=self.bob.id), self.found())

    def test_filters_require_login(self):
        with self.client.session_transaction() as session:
            session.clear()
        self.assertError(self.get(search="sea"), 401, "unauthorized")
