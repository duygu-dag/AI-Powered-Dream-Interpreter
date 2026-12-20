"""Application factory for the AI-Powered Dream Interpreter."""
import os

from flask import Flask, jsonify
from werkzeug.routing import IntegerConverter

from . import db
from .ai import bp as ai_bp
from .auth import bp as auth_bp
from .config import Config
from .dreams import bp as dreams_bp
from .errors import error_response, register_error_handlers
from .pages import bp as pages_bp
from .security import load_current_user


class IdConverter(IntegerConverter):
    """URL part for database ids, used as `<id:dream_id>`.

    Like `<int:...>`, but at most 19 digits (SQLite's largest INTEGER has 19),
    so absurdly long numbers are a plain 404 for every HTTP method. Values that
    still exceed SQLite's range are treated as missing ids by app/models.py.
    """
    regex = r"\d{1,19}"


def create_app(test_config=None):
    """Create and configure the Flask application.

    test_config: optional dict of settings that override the defaults
    (the tests use it to point DATABASE at a temporary file).
    """
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        GEMINI_API_KEY=os.environ.get("GEMINI_API_KEY"),
        GEMINI_MODEL=os.environ.get("GEMINI_MODEL") or Config.GEMINI_MODEL,
        DATABASE=os.path.join(app.instance_path, "dreams.sqlite3"),
    )
    if test_config:
        app.config.update(test_config)
    if not app.config["SECRET_KEY"]:
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and set it (see README)."
        )

    os.makedirs(app.instance_path, exist_ok=True)
    app.url_map.converters["id"] = IdConverter  # before any blueprint adds routes
    db.init_app(app)
    register_error_handlers(app)
    app.before_request(load_current_user)

    # One blueprint per team member, so everyone works in their own package
    # and nobody needs to edit this file to add routes.
    app.register_blueprint(dreams_bp)  # Duygu Dağ: dream journal API
    app.register_blueprint(auth_bp)    # Aslı Sıla Çaralan: register, login, profile
    app.register_blueprint(ai_bp)      # Berra Ersoy: Gemini, interpretations, analytics
    app.register_blueprint(pages_bp)   # Simge Durak: HTML pages

    @app.get("/api/health")
    def health():
        """Report whether the database exists and has the expected schema."""
        version = db.get_db().execute("PRAGMA user_version").fetchone()[0]
        if version != db.SCHEMA_VERSION:
            return error_response(
                503, "database_not_ready",
                "The database is missing or outdated. Run `flask init-db` (see README).",
            )
        return jsonify(status="ok", schema_version=version)

    return app
