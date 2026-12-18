"""HTML pages, templates and static files. Owner: Simge Durak.

This blueprint is already registered in create_app(); add page routes to `bp`.
Templates go in app/templates/ and static files in app/static/.
Pages call the JSON API with same-origin fetch(); see README, "Dream API".
Choices for the dream type and wake mood drop-downs: app.models.DREAM_TYPES
and app.models.WAKE_MOODS.
"""
from flask import Blueprint

bp = Blueprint("pages", __name__)
