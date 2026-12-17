import os
from pathlib import Path
from dataclasses import asdict
from flask import Flask, request, session, jsonify, abort
from .models import database, initialize, save_dream, list_dreams, delete_dream

def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY"),
                      DATABASE=Path(app.instance_path) / "dreams.sqlite3",
                      SESSION_COOKIE_SAMESITE="Lax")
    app.config.update(config or {})
    if not app.secret_key:
        raise RuntimeError("Set SECRET_KEY before starting Flask.")
    path = app.config["DATABASE"]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    initialize(path)

    @app.get("/")
    def status():
        return jsonify(project="AI-Powered Dream Interpreter", status="Backend ready")

    @app.before_request
    def require_owner():
        if request.blueprint is None and request.path.startswith("/api/dreams"):
            if not session.get("user_id"):
                abort(401)

    @app.get("/api/dreams")
    def journal():
        with database(path) as db:
            return jsonify([asdict(d) for d in list_dreams(db, session["user_id"])])

    @app.post("/api/dreams")
    def save():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        with database(path) as db:
            try:
                dream = save_dream(db, session["user_id"], data.get("content"))
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(asdict(dream)), 201

    @app.delete("/api/dreams/<int:dream_id>")
    def remove(dream_id):
        with database(path) as db:
            if not delete_dream(db, session["user_id"], dream_id):
                abort(404)
        return "", 204

    return app

if __name__ == "__main__":
    create_app().run(port=5001)
