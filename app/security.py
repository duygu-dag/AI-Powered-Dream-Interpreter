"""Login session helpers shared by every blueprint.

The session cookie stores only the user's id. Before every request,
load_current_user() turns it into `g.user` (a models.User, or None when
nobody is logged in). Templates can read it as `g.user` too.
"""
from functools import wraps

from flask import abort, g, session

from .db import get_db
from .models import get_user_by_id

SESSION_USER_KEY = "user_id"


def load_current_user():
    """Set g.user for this request and drop sessions whose user no longer exists."""
    g.user = None
    user_id = session.get(SESSION_USER_KEY)
    if user_id is None:
        return
    g.user = get_user_by_id(get_db(), user_id)  # None for invalid or deleted ids
    if g.user is None:
        session.clear()  # deleted account or invalid value: log this browser out


def log_in_user(user):
    """Start a fresh session for `user`. Call it only after the password is verified."""
    session.clear()
    session[SESSION_USER_KEY] = user.id
    g.user = user


def log_out_user():
    """End the session."""
    session.clear()
    g.user = None


def login_required(view):
    """Decorator: answer 401 unless a user is logged in. Use g.user inside the view."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            abort(401, description="Please log in to continue.")
        return view(*args, **kwargs)
    return wrapped_view
