"""Authentication, sessions and profile. Owner: Aslı Sıla Çaralan.

All routes live in routes.py under the /api/auth prefix, so errors use the
shared JSON format from app/errors.py (see README, "Auth API").

Built on the shared helpers (see README, "Team integration"):
- app.models: create_user, get_user_by_username, get_user_by_email,
  get_password_hash (reads the STORED hash), update_user, update_password_hash,
  count_dreams
- app.security: log_in_user, log_out_user, login_required, g.user
- werkzeug.security: generate_password_hash / check_password_hash
"""
from flask import Blueprint

bp = Blueprint("auth", __name__, url_prefix="/api/auth")

from . import routes  # noqa: E402,F401  (registers the routes on bp)
