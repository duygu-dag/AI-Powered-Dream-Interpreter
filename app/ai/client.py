"""Google Gemini API client wrapper and AI domain exceptions.

Never hardcodes or logs GEMINI_API_KEY. Reads settings from Flask's
`current_app.config` via `get_gemini_client()`.
"""
import json
import re
import time

from flask import current_app

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover - allows running unit tests before SDK install
    genai = None
    genai_types = None

CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


class AIError(RuntimeError):
    """Base domain error for AI operations, mapped to JSON by the ai blueprint."""

    status_code = 502
    error_code = "ai_error"

    def __init__(self, message, *, status_code=None, error_code=None):
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code


class AIConfigError(AIError):
    """AI feature is not configured (e.g. missing GEMINI_API_KEY)."""

    status_code = 503
    error_code = "ai_not_configured"


class AIAuthError(AIError):
    """Configured GEMINI_API_KEY was rejected by Google Gemini."""

    status_code = 502
    error_code = "ai_auth_error"


class AIRateLimitError(AIError):
    """Gemini API quota or rate limit was exceeded."""

    status_code = 429
    error_code = "ai_rate_limited"


class AIServiceUnavailableError(AIError):
    """Gemini API is temporarily unavailable or unreachable."""

    status_code = 503
    error_code = "ai_unavailable"


class AITimeoutError(AIError):
    """Gemini API call timed out."""

    status_code = 504
    error_code = "ai_timeout"


class AIResponseError(AIError):
    """Gemini returned empty, malformed, or schema-invalid JSON."""

    status_code = 502
    error_code = "ai_invalid_response"


class AIUpstreamError(AIError):
    """Unexpected upstream error from the Gemini API."""

    status_code = 502
    error_code = "ai_upstream_error"


def _extract_status_code(exc):
    """Best-effort HTTP status code extraction from google-genai / HTTP errors."""
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, "response", None)
    if response is not None:
        code = getattr(response, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def _classify_exception(exc):
    """Translate SDK / network exceptions into stable AIError subclasses."""
    if isinstance(exc, AIError):
        return exc

    status = _extract_status_code(exc)
    exc_name = type(exc).__name__.lower()
    raw_text = f"{getattr(exc, 'status', '')} {exc}".upper()

    if isinstance(exc, TimeoutError) or "timeout" in exc_name or status == 504 \
            or "DEADLINE_EXCEEDED" in raw_text:
        return AITimeoutError("The AI service took too long to respond. Please try again.")

    if status == 429 or "RESOURCE_EXHAUSTED" in raw_text or "RATE_LIMIT" in raw_text \
            or "QUOTA" in raw_text:
        return AIRateLimitError(
            "AI interpretation quota or rate limit exceeded. Please try again later."
        )

    if status in (401, 403) or "API_KEY_INVALID" in raw_text \
            or "API KEY NOT VALID" in raw_text or "PERMISSION_DENIED" in raw_text \
            or "UNAUTHENTICATED" in raw_text:
        return AIAuthError("The AI service rejected the configured API key.")

    if status == 503 or "UNAVAILABLE" in raw_text or isinstance(exc, ConnectionError):
        return AIServiceUnavailableError(
            "The AI service is temporarily unavailable. Please try again shortly."
        )

    return AIUpstreamError("The AI service encountered an unexpected error.")


def _extract_response_text(response):
    """Pull raw JSON text (or pre-parsed dict) from a Gemini generate_content response."""
    if response is None:
        raise AIResponseError("The AI service returned an empty response.")

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, dict):
        return parsed

    text = getattr(response, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()

    # Fallback: check candidates[0].content.parts
    candidates = getattr(response, "candidates", None) or []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        parts = getattr(content, "parts", None) or []
        chunks = [getattr(part, "text", "") for part in parts if getattr(part, "text", None)]
        joined = "".join(chunks).strip()
        if joined:
            return joined

    raise AIResponseError("The AI service returned an empty response.")


def parse_json_payload(raw):
    """Parse raw text (or dict) from Gemini into a JSON object (dict)."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise AIResponseError("The AI service returned an empty response.")

    cleaned = raw.strip()
    fence = CODE_FENCE_RE.match(cleaned)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        data = json.loads(cleaned)
    except (TypeError, json.JSONDecodeError) as error:
        raise AIResponseError("The AI service returned malformed JSON.") from error

    if not isinstance(data, dict):
        raise AIResponseError("The AI service response must be a JSON object.")
    return data


class GeminiClient:
    """Thin, testable wrapper around Google's official `google-genai` SDK."""

    def __init__(self, api_key, *, model="gemini-3.5-flash-lite", timeout=30.0,
                 max_retries=2, retry_backoff=0.5, sdk_client=None):
        if not isinstance(api_key, str) or not api_key.strip():
            raise AIConfigError(
                "GEMINI_API_KEY is not configured. Set it in .env to enable AI interpretations."
            )
        self._api_key = api_key.strip()
        self.model = model or "gemini-3.5-flash-lite"
        self.timeout = float(timeout)
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff = max(0.0, float(retry_backoff))
        self._sdk_client = sdk_client

    def _get_sdk_client(self):
        if self._sdk_client is not None:
            return self._sdk_client
        if genai is None:
            raise AIConfigError(
                "The 'google-genai' package is not installed. Run `pip install -r requirements.txt`."
            )
        http_options = None
        if genai_types is not None and hasattr(genai_types, "HttpOptions"):
            http_options = genai_types.HttpOptions(timeout=max(1, int(self.timeout * 1000)))
        self._sdk_client = genai.Client(api_key=self._api_key, http_options=http_options)
        return self._sdk_client

    def _build_generation_config(self, system_instruction, response_schema):
        if genai_types is not None and hasattr(genai_types, "GenerateContentConfig"):
            return genai_types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_json_schema=response_schema,
                temperature=0.7,
            )
        return {
            "system_instruction": system_instruction,
            "response_mime_type": "application/json",
            "response_json_schema": response_schema,
            "temperature": 0.7,
        }

    def generate_json(self, *, system_instruction, user_prompt, response_schema):
        """Call Gemini for a structured JSON response and return `(payload_dict, model_name)`."""
        sdk_client = self._get_sdk_client()
        config = self._build_generation_config(system_instruction, response_schema)

        last_error = None
        for attempt in range(self.max_retries + 1):
            try:
                response = sdk_client.models.generate_content(
                    model=self.model,
                    contents=user_prompt,
                    config=config,
                )
                raw = _extract_response_text(response)
                payload = parse_json_payload(raw)
                model_version = getattr(response, "model_version", None) or self.model
                return payload, str(model_version)
            except Exception as exc:
                classified = _classify_exception(exc)
                # Retry only transient upstream availability failures.
                if isinstance(classified, AIServiceUnavailableError) and attempt < self.max_retries:
                    last_error = classified
                    if self.retry_backoff > 0:
                        time.sleep(self.retry_backoff * (2 ** attempt))
                    continue
                raise classified from exc

        raise last_error  # pragma: no cover


def get_gemini_client(config=None):
    """Build a GeminiClient using Flask app config settings."""
    cfg = config if config is not None else current_app.config
    return GeminiClient(
        api_key=cfg.get("GEMINI_API_KEY"),
        model=cfg.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        timeout=cfg.get("GEMINI_TIMEOUT_SECONDS", 30.0),
        max_retries=cfg.get("GEMINI_MAX_RETRIES", 2),
        retry_backoff=cfg.get("GEMINI_RETRY_BACKOFF_SECONDS", 0.5),
    )
