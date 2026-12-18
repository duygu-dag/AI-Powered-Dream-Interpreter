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


def _dream_page(favorites_only):
    """One page of dreams plus the total, so the frontend can count pages."""
    limit = _int_query_arg("limit", DEFAULT_PAGE_SIZE)
    offset = _int_query_arg("offset", 0)
    db = get_db()
    dreams = list_dreams(db, g.user.id, limit=limit, offset=offset, favorites_only=favorites_only)
    return jsonify(
        dreams=[asdict(dream) for dream in dreams],
        total=count_dreams(db, g.user.id, favorites_only=favorites_only),
        limit=limit,
        offset=offset,
    )


def _not_found():
    abort(404, description="Dream not found.")


@bp.get("")
@login_required
def list_my_dreams():
    """GET /api/dreams?limit=20&offset=0 -> one page of the user's dreams."""
    return _dream_page(favorites_only=False)


@bp.get("/favorites")
@login_required
def list_my_favorites():
    """GET /api/dreams/favorites?limit=20&offset=0 -> one page of favorite dreams."""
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
