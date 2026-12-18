"""Auth API: registration, login, logout, profile and password change.

Every route answers JSON. Passwords are hashed with werkzeug.security and the
hash never leaves the server: responses use models.User, which has no hash.
The logged-in user always comes from the session (g.user), never from the
request body, so nobody can read or change another user's account.
"""
from dataclasses import asdict

from flask import jsonify, request
from werkzeug.security import generate_password_hash

from ..db import get_db
from ..models import ValidationError, create_user
from ..security import log_in_user
from . import bp

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # long enough for passphrases, short enough to hash quickly


def _json_object():
    """Return the JSON body as a dict. Flask itself answers 415/400 for non-JSON bodies."""
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValidationError("The request body must be a JSON object.")
    return data


def _clean_new_password(password, field="password"):
    """Check the password rules before hashing. The password itself is never stored."""
    if not isinstance(password, str) or \
            not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValidationError(
            f"Password must contain {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.",
            field,
        )
    if not password.strip():
        raise ValidationError("Password cannot consist only of spaces.", field)
    return password


@bp.post("/register")
def register():
    """POST /api/auth/register {"username", "email", "password"} -> 201 the new user.

    The new user is logged in right away. Username and e-mail are checked by
    models.create_user (409 if already registered, case-insensitive).
    """
    data = _json_object()
    password = _clean_new_password(data.get("password"))
    db = get_db()
    with db:
        user = create_user(db, data.get("username"), data.get("email"),
                           generate_password_hash(password))
    log_in_user(user)
    return jsonify(asdict(user)), 201
