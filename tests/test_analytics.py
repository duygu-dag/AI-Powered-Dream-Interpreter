"""Tests for user-scoped dream analytics endpoints (/api/analytics/overview and /api/ai/analytics)."""
from app.models import (
    add_interpretation,
    save_dream,
    set_dream_emotions,
    set_dream_symbols,
    set_favorite,
    update_dream,
)
from tests.base import ApiTestCase


class AnalyticsApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")

    def _seed_sample_data(self):
        """Populate realistic multi-user dream and AI data across two months."""
        with self.db:
            d1 = save_dream(
                self.db, self.alice.id, "Flying over a bright sea",
                dream_date="2026-01-10", dream_type="lucid", wake_mood="happy",
            )
            set_favorite(self.db, self.alice.id, d1.id, True)
            add_interpretation(self.db, self.alice.id, d1.id, "psychological", "Freedom theme")
            add_interpretation(self.db, self.alice.id, d1.id, "symbolic", "Sea archetype")
            set_dream_symbols(self.db, self.alice.id, d1.id, [
                {"symbol": "sea", "meaning": "emotions"},
                {"symbol": "flying", "meaning": "freedom"},
            ])
            set_dream_emotions(self.db, self.alice.id, d1.id, [
                {"emotion": "joy", "score": 0.9},
                {"emotion": "calm", "score": 0.6},
            ])

            d2 = save_dream(
                self.db, self.alice.id, "Chased near a dark sea",
                dream_date="2026-01-20", dream_type="nightmare", wake_mood="scared",
            )
            add_interpretation(self.db, self.alice.id, d2.id, "psychological", "Stress signal")
            set_dream_symbols(self.db, self.alice.id, d2.id, [
                {"symbol": "sea", "meaning": "overwhelm"},
                {"symbol": "shadow", "meaning": "avoidance"},
            ])
            set_dream_emotions(self.db, self.alice.id, d2.id, [
                {"emotion": "fear", "score": 0.8},
                {"emotion": "anxiety", "score": 0.7},
            ])

            d3 = save_dream(
                self.db, self.alice.id, "Walking through a quiet forest",
                dream_date="2026-02-05", dream_type="normal", wake_mood="happy",
            )
            add_interpretation(self.db, self.alice.id, d3.id, "spiritual", "Inner calm")
            set_dream_symbols(self.db, self.alice.id, d3.id, [
                {"symbol": "forest", "meaning": "growth"},
            ])
            set_dream_emotions(self.db, self.alice.id, d3.id, [
                {"emotion": "joy", "score": 0.5},
                {"emotion": "calm", "score": 0.8},
            ])

            # Uninterpreted dream (no AI results yet)
            d4 = save_dream(
                self.db, self.alice.id, "Forgot my keys at school",
                dream_date="2026-02-15", dream_type="recurring", wake_mood="scared",
            )

            # Bob's dream: must NEVER appear in Alice's analytics
            bob_dream = save_dream(
                self.db, self.bob.id, "Bob saw a giant dragon",
                dream_date="2026-01-15", dream_type="nightmare", wake_mood="scared",
            )
            set_favorite(self.db, self.bob.id, bob_dream.id, True)
            add_interpretation(self.db, self.bob.id, bob_dream.id, "cultural", "Dragon lore")
            set_dream_symbols(self.db, self.bob.id, bob_dream.id, [
                {"symbol": "dragon", "meaning": "power"},
            ])
            set_dream_emotions(self.db, self.bob.id, bob_dream.id, [
                {"emotion": "anger", "score": 0.95},
            ])
        return d1, d2, d3, d4, bob_dream

    def test_analytics_endpoints_require_login(self):
        for path in ("/api/analytics/overview", "/api/ai/analytics"):
            with self.subTest(path=path):
                self.assertError(self.client.get(path), 401, "unauthorized")

    def test_empty_user_analytics(self):
        self.log_in(self.alice.id)
        response = self.client.get("/api/analytics/overview")
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(body["summary"], {
            "total_dreams": 0,
            "interpreted_dreams": 0,
            "uninterpreted_dreams": 0,
            "total_interpretations": 0,
            "outdated_dreams": 0,
            "favorite_dreams": 0,
        })
        self.assertEqual(body["top_symbols"], [])
        self.assertEqual(body["emotions"], [])
        self.assertEqual(body["dream_types"], [])
        self.assertEqual(body["styles"], [])
        self.assertEqual(body["wake_mood_comparison"], [])
        self.assertEqual(body["timeline"], [])

    def test_overview_metrics_and_multi_user_isolation(self):
        self._seed_sample_data()
        self.log_in(self.alice.id)
        r_overview = self.client.get("/api/analytics/overview")
        r_alias = self.client.get("/api/ai/analytics")
        self.assertEqual(r_overview.status_code, 200)
        self.assertEqual(r_overview.json, r_alias.json)
        body = r_overview.json

        self.assertEqual(body["summary"], {
            "total_dreams": 4,
            "interpreted_dreams": 3,
            "uninterpreted_dreams": 1,
            "total_interpretations": 4,
            "outdated_dreams": 0,
            "favorite_dreams": 1,
        })

        # Top symbols: "sea" appears twice (50%), Bob's "dragon" is absent
        self.assertEqual(body["top_symbols"][0], {
            "symbol": "sea", "count": 2, "dream_percentage": 50.0,
        })
        self.assertNotIn("dragon", [s["symbol"] for s in body["top_symbols"]])

        # Emotion distribution and average intensity (Bob's "anger" is absent)
        emotions_by_name = {e["emotion"]: e for e in body["emotions"]}
        self.assertNotIn("anger", emotions_by_name)
        self.assertEqual(emotions_by_name["joy"], {
            "emotion": "joy", "count": 2, "average_score": 0.7, "max_score": 0.9,
        })
        self.assertEqual(emotions_by_name["calm"], {
            "emotion": "calm", "count": 2, "average_score": 0.7, "max_score": 0.8,
        })
        self.assertEqual(emotions_by_name["fear"], {
            "emotion": "fear", "count": 1, "average_score": 0.8, "max_score": 0.8,
        })

        # Wake mood comparison against dream types and AI emotions
        mood_map = {item["wake_mood"]: item for item in body["wake_mood_comparison"]}
        self.assertEqual(mood_map["happy"]["dream_count"], 2)
        self.assertEqual(mood_map["happy"]["dream_types"], {"lucid": 1, "normal": 1})
        happy_emotions = {e["emotion"]: e for e in mood_map["happy"]["emotions"]}
        self.assertEqual(happy_emotions["joy"]["average_score"], 0.7)
        self.assertEqual(mood_map["scared"]["dream_count"], 2)
        self.assertEqual(mood_map["scared"]["dream_types"], {"nightmare": 1, "recurring": 1})
        self.assertEqual(mood_map["scared"]["emotions"][0]["emotion"], "fear")

        # Styles breakdown
        self.assertEqual(body["styles"], [
            {"style": "psychological", "count": 2},
            {"style": "spiritual", "count": 1},
            {"style": "symbolic", "count": 1},
        ])

        # Monthly timeline
        self.assertEqual(body["timeline"], [
            {
                "period": "2026-01",
                "dream_count": 2,
                "interpreted_count": 2,
                "nightmare_count": 1,
                "favorite_count": 1,
            },
            {
                "period": "2026-02",
                "dream_count": 2,
                "interpreted_count": 1,
                "nightmare_count": 0,
                "favorite_count": 0,
            },
        ])

        # Verify Bob sees only his own data
        self.log_in(self.bob.id)
        bob_body = self.client.get("/api/analytics/overview").json
        self.assertEqual(bob_body["summary"]["total_dreams"], 1)
        self.assertEqual(bob_body["top_symbols"], [
            {"symbol": "dragon", "count": 1, "dream_percentage": 100.0},
        ])

    def test_date_range_granularity_and_top_n_filters(self):
        self._seed_sample_data()
        self.log_in(self.alice.id)

        response = self.client.get(
            "/api/analytics/overview?date_from=2026-01-01&date_to=2026-01-31"
            "&granularity=day&top_n=2"
        )
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(body["summary"]["total_dreams"], 2)
        self.assertEqual(len(body["top_symbols"]), 2)
        self.assertEqual([t["period"] for t in body["timeline"]], ["2026-01-10", "2026-01-20"])
        self.assertEqual(body["filters"], {
            "date_from": "2026-01-01",
            "date_to": "2026-01-31",
            "include_outdated": False,
            "granularity": "day",
            "top_n": 2,
        })

    def test_outdated_results_excluded_by_default_and_optional_with_flag(self):
        d1, _, _, _, _ = self._seed_sample_data()
        with self.db:
            update_dream(self.db, self.alice.id, d1.id, {"content": "Completely rewritten dream"})

        self.log_in(self.alice.id)
        default_body = self.client.get("/api/analytics/overview").json
        self.assertEqual(default_body["summary"]["interpreted_dreams"], 2)
        self.assertEqual(default_body["summary"]["outdated_dreams"], 1)
        # "flying" belonged only to d1 (now outdated)
        self.assertNotIn("flying", [s["symbol"] for s in default_body["top_symbols"]])

        with_outdated = self.client.get("/api/analytics/overview?include_outdated=true").json
        self.assertEqual(with_outdated["summary"]["interpreted_dreams"], 3)
        self.assertIn("flying", [s["symbol"] for s in with_outdated["top_symbols"]])

    def test_invalid_query_parameters_return_400(self):
        self.log_in(self.alice.id)
        cases = [
            ("date_from=not-a-date", "date_from"),
            ("date_to=2026-02-30", "date_to"),
            ("date_from=2026-02-10&date_to=2026-01-01", "date_to"),
            ("granularity=week", "granularity"),
            ("top_n=0", "top_n"),
            ("top_n=51", "top_n"),
            ("top_n=abc", "top_n"),
            ("include_outdated=yes", "include_outdated"),
        ]
        for query, field in cases:
            with self.subTest(query=query):
                self.assertError(
                    self.client.get(f"/api/analytics/overview?{query}"),
                    400, "validation_error", field,
                )
