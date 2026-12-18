"""Dream journal endpoints. Every route works only on the logged-in user's dreams.

The owner always comes from the session (g.user), never from the request
body, so a user cannot read, create, change or delete someone else's dreams.
"""
from dataclasses import asdict

from flask import Blueprint, abort, g, jsonify, request

from ..db import get_db
from ..models import (
    DEFAULT_PAGE_SIZE,
    ValidationError,
    count_dreams,
    delete_dream,
    get_dream,
    list_dream_emotions,
    list_dream_symbols,
    list_dreams,
    list_interpretations,
    save_dream,
    set_favorite,
    update_dream,
)
from ..security import login_required

bp = Blueprint("dreams", __name__, url_prefix="/api/dreams")

# Optional text filters for the journal list, passed on to list_dreams().
JOURNAL_FILTER_ARGS = ("search", "date_from", "date_to", "dream_type", "wake_mood")


def _json_object():
    """Return the JSON body as a dict. Flask itself answers 415/400 for non-JSON bodies."""
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError("The request body must be a JSON object.")
    return data


def _int_query_arg(name, default):
    value = request.args.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        raise ValidationError(f"'{name}' must be a whole number.", name) from None


def _bool_query_arg(name):
    """?name=true/1 -> True; missing, empty, false or 0 -> False."""
    value = request.args.get(name, "").strip().lower()
    if value in ("", "false", "0"):
        return False
    if value in ("true", "1"):
        return True
    raise ValidationError(f"'{name}' must be true or false.", name)


def _journal_filters(favorites_only):
    """Search and filter options from the query string (see README, "Journal search").

    The same dict goes to list_dreams() and count_dreams(), so `total` always
    counts exactly the dreams the filters select. The model validates the values.
    """
    filters = {name: request.args.get(name) for name in JOURNAL_FILTER_ARGS}
    # Read the query value first, so an invalid one is reported on every list route.
    filters["favorites_only"] = _bool_query_arg("favorites_only") or favorites_only
    return filters


def _dream_page(favorites_only):
    """One page of dreams plus the total, so the frontend can count pages."""
    limit = _int_query_arg("limit", DEFAULT_PAGE_SIZE)
    offset = _int_query_arg("offset", 0)
    filters = _journal_filters(favorites_only)
    db = get_db()
    dreams = list_dreams(db, g.user.id, limit=limit, offset=offset, **filters)
    return jsonify(
        dreams=[asdict(dream) for dream in dreams],
        total=count_dreams(db, g.user.id, **filters),
        limit=limit,
        offset=offset,
    )


def _not_found():
    abort(404, description="Dream not found.")


@bp.get("")
@login_required
def list_my_dreams():
    """GET /api/dreams?limit=20&offset=0 -> one page of the user's dreams.

    Optional filters: search, date_from, date_to, dream_type, wake_mood, favorites_only.
    """
    return _dream_page(favorites_only=False)


@bp.get("/favorites")
@login_required
def list_my_favorites():
    """GET /api/dreams/favorites?limit=20&offset=0 -> one page of favorite dreams.

    Accepts the same filters as GET /api/dreams.
    """
    return _dream_page(favorites_only=True)


@bp.post("")
@login_required
def create_dream():
    """POST /api/dreams {"content": ..., optional: title, dream_date, dream_type, wake_mood, note}."""
    data = _json_object()
    db = get_db()
    with db:
        dream = save_dream(
            db, g.user.id, data.get("content"),
            title=data.get("title"), dream_date=data.get("dream_date"),
            dream_type=data.get("dream_type"), wake_mood=data.get("wake_mood"),
            note=data.get("note"),
        )
    return jsonify(asdict(dream)), 201


@bp.get("/<id:dream_id>")
@login_required
def get_dream_detail(dream_id):
    """GET /api/dreams/<id> -> the dream with its interpretations, symbols and emotions."""
    db = get_db()
    dream = get_dream(db, g.user.id, dream_id)
    if dream is None:
        _not_found()
    return jsonify(
        **asdict(dream),
        interpretations=[asdict(item) for item in list_interpretations(db, g.user.id, dream_id)],
        symbols=[asdict(item) for item in list_dream_symbols(db, g.user.id, dream_id)],
        emotions=[asdict(item) for item in list_dream_emotions(db, g.user.id, dream_id)],
    )


@bp.patch("/<id:dream_id>")
@login_required
def edit_dream(dream_id):
    """PATCH /api/dreams/<id> with any of: title, content, dream_date, dream_type, wake_mood, note.

    Send null to remove an optional value, e.g. {"note": null} deletes the note.
    """
    data = _json_object()
    db = get_db()
    with db:
        dream = update_dream(db, g.user.id, dream_id, data)
    if dream is None:
        _not_found()
    return jsonify(asdict(dream))


@bp.put("/<id:dream_id>/favorite")
@login_required
def add_favorite(dream_id):
    """PUT /api/dreams/<id>/favorite -> the dream, now a favorite (safe to repeat)."""
    return _set_favorite(dream_id, True)


@bp.delete("/<id:dream_id>/favorite")
@login_required
def remove_favorite(dream_id):
    """DELETE /api/dreams/<id>/favorite -> the dream, no longer a favorite (safe to repeat)."""
    return _set_favorite(dream_id, False)


def _set_favorite(dream_id, is_favorite):
    db = get_db()
    with db:
        dream = set_favorite(db, g.user.id, dream_id, is_favorite)
    if dream is None:
        _not_found()
    return jsonify(asdict(dream))


@bp.delete("/<id:dream_id>")
@login_required
def remove_dream(dream_id):
    """DELETE /api/dreams/<id> -> 204, or 404 if missing or owned by someone else."""
    db = get_db()
    with db:
        deleted = delete_dream(db, g.user.id, dream_id)
    if not deleted:
        _not_found()
    return "", 204
