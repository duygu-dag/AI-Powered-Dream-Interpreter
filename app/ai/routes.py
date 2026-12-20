"""AI interpretation and personal dream analytics endpoints.

Every route requires an authenticated session (`@login_required`) and scopes
all reads and writes to `g.user.id`. Another user's dream always answers 404.
"""
from dataclasses import asdict

from flask import abort, current_app, g, jsonify, request

from ..db import get_db
from ..errors import error_response
from ..models import (
    ValidationError,
    get_dream,
    list_dream_emotions,
    list_dream_symbols,
    list_interpretations,
)
from ..security import login_required
from . import bp
from .analytics import DEFAULT_TOP_N, get_user_analytics
from .client import AIError
from .prompts import get_style_metadata
from .service import interpret_dream

INTERPRET_BODY_FIELDS = {"style", "force"}
AI_INTERPRET_BODY_FIELDS = {"dream_id", "style", "force"}


@bp.errorhandler(AIError)
def handle_ai_error(error):
    """Map AI domain exceptions to the shared JSON error envelope."""
    return error_response(error.status_code, error.error_code, error.message)


def _optional_json_object():
    """Parse a JSON object body; treat an empty body with no payload as `{}`."""
    if not request.is_json and not request.get_data():
        return {}
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError("The request body must be a JSON object.")
    return data


def _required_json_object():
    """Require a JSON object body (non-JSON -> 415, broken JSON -> 400)."""
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError("The request body must be a JSON object.")
    return data


def _reject_unknown_fields(data, allowed):
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValidationError(f"'{unknown[0]}' is not allowed here.", unknown[0])


def _bool_query_arg(name, default=False):
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        return default
    value = raw.strip().lower()
    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False
    raise ValidationError(f"'{name}' must be true or false.", name)


def _int_query_arg(name, default):
    raw = request.args.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValidationError(f"'{name}' must be a whole number.", name) from None


def _not_found():
    abort(404, description="Dream not found.")


@bp.post("/api/dreams/<id:dream_id>/interpret")
@login_required
def interpret_dream_route(dream_id):
    """POST /api/dreams/<id>/interpret {"style"?, "force"?} -> 201 (new) or 200 (cached)."""
    data = _optional_json_object()
    _reject_unknown_fields(data, INTERPRET_BODY_FIELDS)
    result = interpret_dream(
        get_db(),
        g.user.id,
        dream_id,
        style=data.get("style"),
        force=data.get("force", False),
    )
    if result is None:
        _not_found()
    status = 200 if result.cached else 201
    return jsonify(result.to_dict()), status


@bp.post("/api/ai/interpret")
@login_required
def interpret_dream_by_body_route():
    """POST /api/ai/interpret {"dream_id", "style"?, "force"?} -> 201 (new) or 200 (cached)."""
    data = _required_json_object()
    _reject_unknown_fields(data, AI_INTERPRET_BODY_FIELDS)
    dream_id = data.get("dream_id")
    if isinstance(dream_id, bool) or not isinstance(dream_id, int) or dream_id < 1:
        raise ValidationError("dream_id must be a positive whole number.", "dream_id")
    result = interpret_dream(
        get_db(),
        g.user.id,
        dream_id,
        style=data.get("style"),
        force=data.get("force", False),
    )
    if result is None:
        _not_found()
    status = 200 if result.cached else 201
    return jsonify(result.to_dict()), status


@bp.get("/api/dreams/<id:dream_id>/interpretations")
@login_required
def list_dream_interpretations_route(dream_id):
    """GET /api/dreams/<id>/interpretations -> interpretation history, symbols and emotions."""
    include_outdated = _bool_query_arg("include_outdated", default=True)
    db = get_db()
    dream = get_dream(db, g.user.id, dream_id)
    if dream is None:
        _not_found()

    interpretations = list_interpretations(db, g.user.id, dream.id)
    symbols = list_dream_symbols(db, g.user.id, dream.id)
    emotions = list_dream_emotions(db, g.user.id, dream.id)
    has_outdated = any(
        item.is_outdated for item in (*interpretations, *symbols, *emotions)
    )

    if not include_outdated:
        interpretations = [item for item in interpretations if not item.is_outdated]
        symbols = [item for item in symbols if not item.is_outdated]
        emotions = [item for item in emotions if not item.is_outdated]

    return jsonify(
        dream_id=dream.id,
        interpretations=[asdict(item) for item in interpretations],
        symbols=[asdict(item) for item in symbols],
        emotions=[asdict(item) for item in emotions],
        has_outdated=has_outdated,
    )


@bp.get("/api/ai/styles")
@login_required
def list_ai_styles_route():
    """GET /api/ai/styles -> supported interpretation styles and emotion categories."""
    allowed_styles = tuple(current_app.config.get("INTERPRETATION_STYLES", ()))
    emotion_categories = tuple(current_app.config.get("EMOTION_CATEGORIES", ()))
    return jsonify(
        styles=get_style_metadata(allowed_styles),
        default_style=allowed_styles[0] if allowed_styles else None,
        emotions=list(emotion_categories),
        model=current_app.config.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
    )


@bp.get("/api/analytics/overview")
@bp.get("/api/ai/analytics")
@login_required
def analytics_overview_route():
    """GET /api/analytics/overview (and /api/ai/analytics) -> personal dream statistics."""
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")
    include_outdated = _bool_query_arg("include_outdated", default=False)
    granularity = request.args.get("granularity")
    top_n = _int_query_arg("top_n", DEFAULT_TOP_N)

    overview = get_user_analytics(
        get_db(),
        g.user.id,
        date_from=date_from,
        date_to=date_to,
        include_outdated=include_outdated,
        granularity=granularity,
        top_n=top_n,
    )
    return jsonify(overview)
