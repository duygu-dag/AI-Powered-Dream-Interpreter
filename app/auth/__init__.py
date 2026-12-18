"""Authentication, sessions and profile. Owner: Aslı Sıla Çaralan.

This blueprint is already registered in create_app(); add routes to `bp`
(for example in a routes.py module imported at the bottom of this file).

Ready-made helpers (see README, "Team integration"):
- app.models: create_user, get_user_by_username, get_user_by_email,
  get_password_hash, update_user, update_password_hash, delete_user,
  list_dreams, count_dreams (journal pages; favorites_only=True for favorites)
- app.security: log_in_user, log_out_user, login_required, g.user
"""
from flask import Blueprint

bp = Blueprint("auth", __name__)
