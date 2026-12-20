"""Default application settings.

Secrets (SECRET_KEY, GEMINI_API_KEY) are not stored here: create_app() reads
them from environment variables, which the `flask` command loads from .env.
"""


class Config:
    # Reject request bodies larger than 1 MB before they reach any view.
    MAX_CONTENT_LENGTH = 1024 * 1024

    # Session cookie: not readable from JavaScript and not sent on
    # cross-site sub-requests (basic CSRF protection).
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Suggested categories for the AI module (owner: Berra Ersoy).
    # The database does NOT restrict these values: styles and emotions are
    # stored as normalized free text, so this list can change at any time
    # without a schema change. Read them with current_app.config[...].
    INTERPRETATION_STYLES = ("psychological", "symbolic", "spiritual", "cultural")
    EMOTION_CATEGORIES = (
        "joy", "fear", "sadness", "anger", "surprise", "anxiety", "calm", "confusion",
    )

    # Google Gemini client defaults (GEMINI_API_KEY is loaded from .env in create_app()).
    GEMINI_MODEL = "gemini-3.5-flash-lite"
    GEMINI_TIMEOUT_SECONDS = 30.0
    GEMINI_MAX_RETRIES = 2
    GEMINI_RETRY_BACKOFF_SECONDS = 0.5
