"""Frontend HTML page routes for the AI-Powered Dream Interpreter.

All data mutations and queries are performed by the browser against the
existing JSON API (/api/auth, /api/dreams, /api/ai, /api/analytics) using
same-origin fetch() requests. Page routes only render templates and handle
browser-friendly login redirects using g.user.
"""
from functools import wraps
from urllib.parse import urlsplit

from flask import current_app, g, redirect, render_template, request, url_for

from ..models import DREAM_TYPES, WAKE_MOODS
from . import bp

DREAM_TYPE_LABELS = {
    "normal": "Normal Dream",
    "nightmare": "Nightmare",
    "lucid": "Lucid Dream",
    "recurring": "Recurring Dream",
}

WAKE_MOOD_LABELS = {
    "happy": "Happy",
    "peaceful": "Peaceful",
    "confused": "Confused",
    "anxious": "Anxious",
    "sad": "Sad",
    "scared": "Scared",
}

STYLE_LABELS = {
    "psychological": "Psychological",
    "symbolic": "Symbolic",
    "spiritual": "Spiritual",
    "cultural": "Cultural",
}


def _safe_next_url(target):
    """Allow only local relative paths for post-login redirects."""
    if not target or not isinstance(target, str):
        return None
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def _page_login_required(view):
    """Redirect unauthenticated browser requests to /login with a safe ?next= URL."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            next_path = request.full_path.rstrip("?")
            return redirect(url_for("pages.login_page", next=next_path))
        return view(*args, **kwargs)
    return wrapped_view


@bp.app_context_processor
def inject_ui_choices():
    """Expose shared form choices and label maps to all frontend templates."""
    dream_type_options = [
        {"code": code, "label": DREAM_TYPE_LABELS.get(code, code.title())}
        for code in DREAM_TYPES
    ]
    wake_mood_options = [
        {"code": code, "label": WAKE_MOOD_LABELS.get(code, code.title())}
        for code in WAKE_MOODS
    ]
    style_codes = tuple(current_app.config.get("INTERPRETATION_STYLES", ()))
    style_options = [
        {"code": code, "label": STYLE_LABELS.get(code, code.title())}
        for code in style_codes
    ]
    return {
        "dream_type_options": dream_type_options,
        "wake_mood_options": wake_mood_options,
        "style_options": style_options,
        "dream_type_labels": DREAM_TYPE_LABELS,
        "wake_mood_labels": WAKE_MOOD_LABELS,
    }


@bp.get("/")
def home_page():
    """Landing page introducing the celestial dream journal and AI interpreter."""
    return render_template("pages/home.html")


@bp.get("/register")
def register_page():
    """Account registration page."""
    if g.user is not None:
        return redirect(url_for("pages.journal_page"))
    next_url = _safe_next_url(request.args.get("next")) or url_for("pages.journal_page")
    return render_template("pages/register.html", next_url=next_url)


@bp.get("/login")
def login_page():
    """Account sign-in page."""
    if g.user is not None:
        return redirect(url_for("pages.journal_page"))
    next_url = _safe_next_url(request.args.get("next")) or url_for("pages.journal_page")
    return render_template("pages/login.html", next_url=next_url)


@bp.get("/profile")
@_page_login_required
def profile_page():
    """User profile overview, account details update, and password change."""
    return render_template("pages/profile.html")


@bp.get("/dreams")
@_page_login_required
def journal_page():
    """Dream journal list with search, filters, favorites toggle, and pagination."""
    favorites_only = request.args.get("favorites", "").strip().lower() in ("1", "true", "yes")
    return render_template("pages/journal.html", favorites_only=favorites_only)


@bp.get("/dreams/favorites")
@_page_login_required
def favorites_page():
    """Dedicated route for viewing favorite dreams."""
    return render_template("pages/journal.html", favorites_only=True)


@bp.get("/dreams/new")
@_page_login_required
def new_dream_page():
    """New dream submission page."""
    return render_template("pages/dream_form.html", mode="create", dream_id=None)


@bp.get("/dreams/<id:dream_id>")
@_page_login_required
def dream_detail_page(dream_id):
    """Dream detail page with metadata, edit/delete actions, and AI insights."""
    return render_template("pages/dream_detail.html", dream_id=dream_id)


@bp.get("/dreams/<id:dream_id>/edit")
@_page_login_required
def edit_dream_page(dream_id):
    """Dream editing page reusing the dream submission form."""
    return render_template("pages/dream_form.html", mode="edit", dream_id=dream_id)


@bp.get("/dreams/<id:dream_id>/interpretation")
@_page_login_required
def interpretation_page(dream_id):
    """Dedicated AI interpretation studio and results view for a dream."""
    return render_template("pages/interpretation.html", dream_id=dream_id)


@bp.get("/analytics")
@_page_login_required
def analytics_page():
    """Personal dream analytics and statistics dashboard."""
    return render_template("pages/analytics.html")
