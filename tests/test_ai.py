"""Unit and API tests for the AI dream interpretation module (app/ai/).

All Gemini network calls are mocked with `unittest.mock`; no real API key or
external network access is ever used.
"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.ai.client import (
    AIAuthError,
    AIConfigError,
    AIRateLimitError,
    AIResponseError,
    AIServiceUnavailableError,
    AITimeoutError,
    GeminiClient,
)
from app.ai.prompts import build_dream_analysis_prompt
from app.ai.service import parse_analysis_payload
from app.models import (
    list_dream_emotions,
    list_dream_symbols,
    list_interpretations,
    save_dream,
)
from tests.base import ApiTestCase

SAMPLE_AI_PAYLOAD = {
    "summary": "A vivid flight dream reflecting a desire for freedom.",
    "interpretation": "Flying above the city suggests seeking perspective and autonomy.",
    "reflection": "Where in your waking life do you want more room to breathe?",
    "symbols": [
        {"symbol": "  Flying ", "meaning": "Desire for freedom and control", "category": "action"},
        {"symbol": "Ocean", "meaning": "Deep emotional undercurrents", "category": "nature"},
    ],
    "emotions": [
        {"emotion": "joy", "score": 0.85},
        {"emotion": "calm", "score": 0.6},
    ],
}


class FakeAPIError(Exception):
    """Minimal stand-in for google.genai.errors.APIError."""

    def __init__(self, message, code=None, status=None):
        super().__init__(message)
        self.code = code
        self.status = status


class GeminiClientTests(unittest.TestCase):
    def test_missing_or_blank_api_key_raises_config_error(self):
        for bad_key in (None, "", "   "):
            with self.subTest(api_key=bad_key):
                with self.assertRaises(AIConfigError) as caught:
                    GeminiClient(bad_key)
                self.assertEqual(caught.exception.status_code, 503)
                self.assertEqual(caught.exception.error_code, "ai_not_configured")

    def test_generate_json_parses_plain_and_fenced_json(self):
        cases = [
            json.dumps(SAMPLE_AI_PAYLOAD),
            f"```json\n{json.dumps(SAMPLE_AI_PAYLOAD)}\n```",
        ]
        for raw_text in cases:
            with self.subTest(fenced=raw_text.startswith("```")):
                sdk = MagicMock()
                sdk.models.generate_content.return_value = SimpleNamespace(
                    text=raw_text, model_version="gemini-3.5-flash-lite"
                )
                client = GeminiClient("fake-key", sdk_client=sdk, retry_backoff=0)
                payload, model = client.generate_json(
                    system_instruction="sys", user_prompt="usr", response_schema={}
                )
                self.assertEqual(payload["summary"], SAMPLE_AI_PAYLOAD["summary"])
                self.assertEqual(model, "gemini-3.5-flash-lite")

    def test_malformed_or_empty_json_raises_response_error(self):
        for bad_text in ("", "   ", "{not valid json", "[1, 2, 3]"):
            with self.subTest(raw=bad_text):
                sdk = MagicMock()
                sdk.models.generate_content.return_value = SimpleNamespace(text=bad_text)
                client = GeminiClient("fake-key", sdk_client=sdk, retry_backoff=0)
                with self.assertRaises(AIResponseError) as caught:
                    client.generate_json(
                        system_instruction="sys", user_prompt="usr", response_schema={}
                    )
                self.assertEqual(caught.exception.status_code, 502)
                self.assertEqual(caught.exception.error_code, "ai_invalid_response")

    def test_transient_503_retries_then_succeeds(self):
        sdk = MagicMock()
        sdk.models.generate_content.side_effect = [
            FakeAPIError("Service unavailable", code=503, status="UNAVAILABLE"),
            SimpleNamespace(text=json.dumps(SAMPLE_AI_PAYLOAD), model_version="gemini-3.5-flash-lite"),
        ]
        client = GeminiClient("fake-key", sdk_client=sdk, max_retries=2, retry_backoff=0)
        payload, _ = client.generate_json(
            system_instruction="sys", user_prompt="usr", response_schema={}
        )
        self.assertEqual(payload["interpretation"], SAMPLE_AI_PAYLOAD["interpretation"])
        self.assertEqual(sdk.models.generate_content.call_count, 2)

    def test_exhausted_503_raises_unavailable_error(self):
        sdk = MagicMock()
        sdk.models.generate_content.side_effect = FakeAPIError(
            "Overloaded", code=503, status="UNAVAILABLE"
        )
        client = GeminiClient("fake-key", sdk_client=sdk, max_retries=1, retry_backoff=0)
        with self.assertRaises(AIServiceUnavailableError) as caught:
            client.generate_json(system_instruction="sys", user_prompt="usr", response_schema={})
        self.assertEqual(caught.exception.status_code, 503)
        self.assertEqual(sdk.models.generate_content.call_count, 2)

    def test_rate_limit_timeout_and_auth_errors_fail_fast(self):
        cases = [
            (FakeAPIError("Quota exceeded", code=429, status="RESOURCE_EXHAUSTED"),
             AIRateLimitError, 429, "ai_rate_limited"),
            (TimeoutError("timed out"), AITimeoutError, 504, "ai_timeout"),
            (FakeAPIError("Deadline exceeded", code=504, status="DEADLINE_EXCEEDED"),
             AITimeoutError, 504, "ai_timeout"),
            (FakeAPIError("API_KEY_INVALID", code=401, status="UNAUTHENTICATED"),
             AIAuthError, 502, "ai_auth_error"),
        ]
        for error, expected_cls, status, code in cases:
            with self.subTest(code=code):
                sdk = MagicMock()
                sdk.models.generate_content.side_effect = error
                client = GeminiClient("fake-key", sdk_client=sdk, max_retries=2, retry_backoff=0)
                with self.assertRaises(expected_cls) as caught:
                    client.generate_json(
                        system_instruction="sys", user_prompt="usr", response_schema={}
                    )
                self.assertEqual(caught.exception.status_code, status)
                self.assertEqual(caught.exception.error_code, code)
                self.assertEqual(sdk.models.generate_content.call_count, 1)


class NormalizationAndPromptTests(ApiTestCase):
    def test_prompt_changes_by_style_and_includes_dream_context(self):
        alice = self.make_user("alice")
        with self.db:
            dream = save_dream(
                self.db, alice.id, "I ran through a glass forest.",
                title="Glass Forest", dream_type="lucid", wake_mood="anxious",
                note="Woke up sweating",
            )
        emotions = self.app.config["EMOTION_CATEGORIES"]
        sys_psych, user_prompt = build_dream_analysis_prompt(dream, "psychological", emotions)
        sys_symb, _ = build_dream_analysis_prompt(dream, "symbolic", emotions)
        self.assertNotEqual(sys_psych, sys_symb)
        self.assertIn("psychological", sys_psych.lower())
        self.assertIn("symbolic", sys_symb.lower())
        self.assertIn("Glass Forest", user_prompt)
        self.assertIn("I ran through a glass forest.", user_prompt)
        self.assertIn("anxious", user_prompt)

    def test_parse_analysis_payload_normalizes_symbols_and_emotion_synonyms(self):
        emotions = self.app.config["EMOTION_CATEGORIES"]
        raw = {
            "summary": "Short summary.",
            "interpretation": "Detailed reading.",
            "reflection": "What stood out most?",
            "symbols": [
                {"name": "  Dark   Forest ", "significance": "The unknown", "category": "Place"},
                {"symbol": "dark forest", "meaning": "Duplicate ignored"},
            ],
            "emotions": [
                {"category": "Scared", "intensity": 0.4},
                {"emotion": "FEAR", "score": 0.85},
                {"emotion": "Peaceful", "score": 0.3},
                {"emotion": "nostalgia", "score": 0.9},  # not in EMOTION_CATEGORIES -> dropped
            ],
        }
        parsed = parse_analysis_payload(raw, emotions)
        self.assertIn("Short summary.", parsed.formatted_content)
        self.assertIn("Detailed reading.", parsed.formatted_content)
        self.assertIn("What stood out most?", parsed.formatted_content)
        self.assertEqual(parsed.symbols, [{"symbol": "dark forest", "meaning": "The unknown"}])
        self.assertEqual(parsed.symbols_detail[0]["category"], "place")
        self.assertEqual(
            parsed.emotions,
            [{"emotion": "fear", "score": 0.85}, {"emotion": "calm", "score": 0.3}],
        )

    def test_parse_analysis_payload_rejects_invalid_schema(self):
        emotions = self.app.config["EMOTION_CATEGORIES"]
        bad_payloads = [
            {"symbols": [], "emotions": []},  # missing interpretation
            {"interpretation": "   ", "symbols": [], "emotions": []},
            {"interpretation": "ok", "symbols": "not-a-list", "emotions": []},
            {"interpretation": "ok", "symbols": [{"meaning": "missing name"}], "emotions": []},
            {"interpretation": "ok", "symbols": [], "emotions": "not-a-list"},
            {"interpretation": "ok", "symbols": [], "emotions": [{"emotion": "fear", "score": 1.5}]},
            {"interpretation": "ok", "symbols": [], "emotions": [{"emotion": "fear", "score": True}]},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=str(payload)[:60]):
                with self.assertRaises(AIResponseError):
                    parse_analysis_payload(payload, emotions)


class DreamInterpretationApiTests(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.alice = self.make_user("alice")
        self.bob = self.make_user("bob")

    def create_dream(self, content="I was flying over the ocean at night.", **fields):
        return self.client.post("/api/dreams", json={"content": content, **fields}).json

    def make_mock_client(self, payload=None, model="gemini-3.5-flash-lite", side_effect=None):
        client = MagicMock()
        if side_effect is not None:
            client.generate_json.side_effect = side_effect
        else:
            client.generate_json.return_value = (payload or SAMPLE_AI_PAYLOAD, model)
        return client

    def test_all_ai_endpoints_require_login(self):
        routes = [
            ("GET", "/api/ai/styles"),
            ("POST", "/api/dreams/1/interpret"),
            ("POST", "/api/ai/interpret"),
            ("GET", "/api/dreams/1/interpretations"),
        ]
        for method, path in routes:
            with self.subTest(method=method, path=path):
                response = self.client.open(path, method=method, json={})
                self.assertError(response, 401, "unauthorized")

    def test_styles_endpoint_returns_configured_styles_and_emotions(self):
        self.log_in(self.alice.id)
        response = self.client.get("/api/ai/styles")
        self.assertEqual(response.status_code, 200)
        body = response.json
        self.assertEqual(
            [s["code"] for s in body["styles"]],
            list(self.app.config["INTERPRETATION_STYLES"]),
        )
        self.assertEqual(body["default_style"], "psychological")
        self.assertEqual(body["emotions"], list(self.app.config["EMOTION_CATEGORIES"]))
        self.assertEqual(body["model"], self.app.config["GEMINI_MODEL"])

    def test_interpret_dream_persists_results_and_returns_201(self):
        self.log_in(self.alice.id)
        dream = self.create_dream()
        mock_client = self.make_mock_client()

        with patch("app.ai.service.get_gemini_client", return_value=mock_client):
            response = self.client.post(f"/api/dreams/{dream['id']}/interpret")

        self.assertEqual(response.status_code, 201)
        body = response.json
        self.assertFalse(body["cached"])
        self.assertEqual(body["dream_id"], dream["id"])
        self.assertEqual(body["interpretation"]["style"], "psychological")
        self.assertEqual(body["interpretation"]["model"], "gemini-3.5-flash-lite")
        self.assertFalse(body["interpretation"]["is_outdated"])
        self.assertEqual(body["analysis"]["summary"], SAMPLE_AI_PAYLOAD["summary"])
        self.assertEqual([s["symbol"] for s in body["symbols"]], ["flying", "ocean"])
        self.assertEqual(
            [(e["emotion"], e["score"]) for e in body["emotions"]],
            [("joy", 0.85), ("calm", 0.6)],
        )

        # Verify persisted via /api/dreams/<id> and models
        detail = self.client.get(f"/api/dreams/{dream['id']}").json
        self.assertEqual(len(detail["interpretations"]), 1)
        self.assertEqual(len(detail["symbols"]), 2)
        self.assertEqual(len(detail["emotions"]), 2)
        self.assertEqual(len(list_interpretations(self.db, self.alice.id, dream["id"])), 1)
        self.assertEqual(len(list_dream_symbols(self.db, self.alice.id, dream["id"])), 2)
        self.assertEqual(len(list_dream_emotions(self.db, self.alice.id, dream["id"])), 2)

    def test_interpret_via_ai_endpoint_with_explicit_style(self):
        self.log_in(self.alice.id)
        dream = self.create_dream()
        mock_client = self.make_mock_client()

        with patch("app.ai.service.get_gemini_client", return_value=mock_client):
            response = self.client.post(
                "/api/ai/interpret",
                json={"dream_id": dream["id"], "style": "SYMBOLIC"},
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["interpretation"]["style"], "symbolic")

    def test_caching_force_and_multiple_styles_workflow(self):
        self.log_in(self.alice.id)
        dream = self.create_dream()
        mock_client = self.make_mock_client()

        with patch("app.ai.service.get_gemini_client", return_value=mock_client):
            # 1. First request generates psychological interpretation (201)
            r1 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "psychological"}
            )
            self.assertEqual((r1.status_code, r1.json["cached"]), (201, False))
            self.assertEqual(mock_client.generate_json.call_count, 1)

            # 2. Second request with same style returns cached (200) without calling Gemini
            r2 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "psychological"}
            )
            self.assertEqual((r2.status_code, r2.json["cached"]), (200, True))
            self.assertEqual(r2.json["interpretation"]["id"], r1.json["interpretation"]["id"])
            self.assertEqual(mock_client.generate_json.call_count, 1)

            # 3. Different style calls Gemini and adds a second interpretation (201)
            r3 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "cultural"}
            )
            self.assertEqual((r3.status_code, r3.json["cached"]), (201, False))
            self.assertEqual(r3.json["interpretation"]["style"], "cultural")
            self.assertEqual(mock_client.generate_json.call_count, 2)

            # 4. force=True regenerates even when an up-to-date interpretation exists
            r4 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret",
                json={"style": "psychological", "force": True},
            )
            self.assertEqual((r4.status_code, r4.json["cached"]), (201, False))
            self.assertNotEqual(r4.json["interpretation"]["id"], r1.json["interpretation"]["id"])
            self.assertEqual(mock_client.generate_json.call_count, 3)

        history = self.client.get(f"/api/dreams/{dream['id']}/interpretations").json
        self.assertEqual(len(history["interpretations"]), 3)
        self.assertFalse(history["has_outdated"])

    def test_editing_dream_content_marks_outdated_and_triggers_fresh_interpretation(self):
        self.log_in(self.alice.id)
        dream = self.create_dream("I climbed a tall mountain.")
        updated_payload = {
            "summary": "A storm dream about navigating sudden change.",
            "interpretation": "Standing in rain points to emotional release.",
            "reflection": "What feelings are ready to be released?",
            "symbols": [{"symbol": "storm", "meaning": "Sudden emotional shift"}],
            "emotions": [{"emotion": "anxiety", "score": 0.75}],
        }
        mock_client = self.make_mock_client()
        mock_client.generate_json.side_effect = [
            (SAMPLE_AI_PAYLOAD, "gemini-3.5-flash-lite"),
            (updated_payload, "gemini-3.5-flash-lite"),
        ]

        with patch("app.ai.service.get_gemini_client", return_value=mock_client):
            r1 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "psychological"}
            )
            self.assertEqual(r1.status_code, 201)

            # Editing only personal note keeps AI results current
            self.client.patch(f"/api/dreams/{dream['id']}", json={"note": "Still thinking"})
            r_still_cached = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "psychological"}
            )
            self.assertEqual((r_still_cached.status_code, r_still_cached.json["cached"]), (200, True))
            self.assertEqual(mock_client.generate_json.call_count, 1)

            # Editing content marks prior interpretation, symbols & emotions outdated
            self.client.patch(
                f"/api/dreams/{dream['id']}", json={"content": "I stood in a heavy storm."}
            )
            hist_before = self.client.get(f"/api/dreams/{dream['id']}/interpretations").json
            self.assertTrue(hist_before["has_outdated"])
            self.assertTrue(hist_before["interpretations"][0]["is_outdated"])
            hist_current_only = self.client.get(
                f"/api/dreams/{dream['id']}/interpretations?include_outdated=false"
            ).json
            self.assertEqual(hist_current_only["interpretations"], [])
            self.assertEqual(hist_current_only["symbols"], [])

            # Re-interpreting with force=False automatically calls Gemini because prior is outdated
            r2 = self.client.post(
                f"/api/dreams/{dream['id']}/interpret", json={"style": "psychological"}
            )
            self.assertEqual((r2.status_code, r2.json["cached"]), (201, False))
            self.assertFalse(r2.json["interpretation"]["is_outdated"])
            self.assertEqual(r2.json["symbols"], [
                {"symbol": "storm", "meaning": "Sudden emotional shift", "is_outdated": False}
            ])
            self.assertEqual(r2.json["emotions"], [
                {"emotion": "anxiety", "score": 0.75, "is_outdated": False}
            ])
            self.assertEqual(mock_client.generate_json.call_count, 2)

        # History contains both the outdated original and the new current interpretation
        hist_after = self.client.get(f"/api/dreams/{dream['id']}/interpretations").json
        self.assertEqual(len(hist_after["interpretations"]), 2)
        self.assertFalse(hist_after["interpretations"][0]["is_outdated"])
        self.assertTrue(hist_after["interpretations"][1]["is_outdated"])

    def test_other_users_dream_returns_404_and_never_calls_gemini(self):
        self.log_in(self.alice.id)
        dream = self.create_dream("Alice's private dream")
        self.log_in(self.bob.id)
        mock_client = self.make_mock_client()

        with patch("app.ai.service.get_gemini_client", return_value=mock_client):
            self.assertError(
                self.client.post(f"/api/dreams/{dream['id']}/interpret", json={}),
                404, "not_found",
            )
            self.assertError(
                self.client.post("/api/ai/interpret", json={"dream_id": dream["id"]}),
                404, "not_found",
            )
            self.assertError(
                self.client.get(f"/api/dreams/{dream['id']}/interpretations"),
                404, "not_found",
            )
        mock_client.generate_json.assert_not_called()

    def test_validation_errors(self):
        self.log_in(self.alice.id)
        dream = self.create_dream()
        url = f"/api/dreams/{dream['id']}/interpret"

        self.assertError(self.client.post(url, json={"style": "astrology"}),
                         400, "validation_error", "style")
        self.assertError(self.client.post(url, json={"style": 123}),
                         400, "validation_error", "style")
        self.assertError(self.client.post(url, json={"force": "yes"}),
                         400, "validation_error", "force")
        self.assertError(self.client.post(url, json={"user_id": self.bob.id}),
                         400, "validation_error", "user_id")
        self.assertError(self.client.post(url, json=["psychological"]),
                         400, "validation_error")
        self.assertError(
            self.client.post(url, data="style=symbolic",
                             content_type="application/x-www-form-urlencoded"),
            415, "unsupported_media_type",
        )
        self.assertError(
            self.client.post(url, data="{broken", content_type="application/json"),
            400, "bad_request",
        )
        self.assertError(
            self.client.post("/api/ai/interpret", json={"dream_id": "abc"}),
            400, "validation_error", "dream_id",
        )
        self.assertError(
            self.client.post("/api/ai/interpret", json={"dream_id": True}),
            400, "validation_error", "dream_id",
        )
        self.assertError(
            self.client.get(f"/api/dreams/{dream['id']}/interpretations?include_outdated=maybe"),
            400, "validation_error", "include_outdated",
        )

    def test_upstream_ai_errors_return_consistent_json_and_leave_db_clean(self):
        self.log_in(self.alice.id)
        dream = self.create_dream()
        url = f"/api/dreams/{dream['id']}/interpret"

        # 1. Missing GEMINI_API_KEY (default in TEST_CONFIG) -> 503 ai_not_configured
        self.app.config["GEMINI_API_KEY"] = None
        self.assertError(self.client.post(url, json={}), 503, "ai_not_configured")

        # 2. Rate limit, timeout, invalid LLM JSON, unavailable
        error_cases = [
            (AIRateLimitError("Quota exceeded."), 429, "ai_rate_limited"),
            (AITimeoutError("Timed out."), 504, "ai_timeout"),
            (AIResponseError("Malformed JSON."), 502, "ai_invalid_response"),
            (AIServiceUnavailableError("Unavailable."), 503, "ai_unavailable"),
            (AIAuthError("Bad API key."), 502, "ai_auth_error"),
        ]
        for exc, status, code in error_cases:
            with self.subTest(code=code):
                mock_client = self.make_mock_client(side_effect=exc)
                with patch("app.ai.service.get_gemini_client", return_value=mock_client):
                    self.assertError(self.client.post(url, json={}), status, code)

        # No partial rows persisted on any failed call
        self.assertEqual(self.count_rows("interpretations"), 0)
        self.assertEqual(self.count_rows("dream_symbols"), 0)
        self.assertEqual(self.count_rows("dream_emotions"), 0)
