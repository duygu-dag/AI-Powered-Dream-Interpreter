"""Auth API: registration, login, logout, profile and password change.

Every route answers JSON. Passwords are hashed with werkzeug.security and the
hash never leaves the server: responses use models.User, which has no hash.
The logged-in user always comes from the session (g.user), never from the
request body, so nobody can read or change another user's account.
"""
from dataclasses import asdict

from flask import g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from ..errors import error_response
from ..models import (
    ValidationError,
    count_dreams,
    create_user,
    get_password_hash,
    get_user_by_email,
    get_user_by_username,
)
from ..security import log_in_user, log_out_user, login_required
from . import bp

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # long enough for passphrases, short enough to hash quickly

# Checked when the account does not exist, so a failed login takes about as
# long for an unknown user as for a wrong password (no hint which one it was).
_DUMMY_HASH = generate_password_hash("not-a-real-password")
INVALID_LOGIN_MESSAGE = "Invalid username/e-mail or password."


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


def _find_user(login):
    """The user whose username or e-mail is `login` (case-insensitive), or None."""
    login = login.strip()
    if "@" in login:
        return get_user_by_email(get_db(), login)
    return get_user_by_username(get_db(), login)


def _password_matches(user, password):
    """True if `password` is the user's password. Always does the same hashing work."""
    stored = get_password_hash(get_db(), user.id) if user else None
    matches = check_password_hash(stored or _DUMMY_HASH, password)
    return user is not None and matches


@bp.post("/login")
def login():
    """POST /api/auth/login {"login": username or e-mail, "password"} -> 200 the user.

    Wrong username, e-mail or password all give the same 401 answer, so the
    response does not reveal which accounts exist.
    """
    data = _json_object()
    login_name, password = data.get("login"), data.get("password")
    if not isinstance(login_name, str) or not login_name.strip():
        raise ValidationError("Enter your username or e-mail address.", "login")
    if not isinstance(password, str) or not password:
        raise ValidationError("Enter your password.", "password")
    user = _find_user(login_name)
    if not _password_matches(user, password):
        return error_response(401, "invalid_credentials", INVALID_LOGIN_MESSAGE)
    log_in_user(user)  # clears any old session data first
    return jsonify(asdict(user))


@bp.post("/logout")
def logout():
    """POST /api/auth/logout -> 204. Safe to call when already logged out."""
    log_out_user()
    return "", 204


@bp.get("/me")
@login_required
def get_profile():
    """GET /api/auth/me -> the logged-in user plus dream and favorite counts."""
    db = get_db()
    return jsonify(
        **asdict(g.user),
        dream_count=count_dreams(db, g.user.id),
        favorite_count=count_dreams(db, g.user.id, favorites_only=True),
    )
