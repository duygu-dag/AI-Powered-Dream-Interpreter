"""HTML pages, templates and static files. Owner: Simge Durak.

This blueprint is already registered in create_app(); page routes live in
`routes.py`, templates in `app/templates/`, and static assets in `app/static/`.
Pages consume the existing JSON API via same-origin fetch() calls.
"""
from flask import Blueprint

bp = Blueprint("pages", __name__)

from . import routes  # noqa: E402,F401  (registers the page routes on bp)
