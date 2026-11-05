"""Flask app factory."""
from __future__ import annotations

from flask import Flask, request

from bumi_server_high.server import deps
from bumi_server_high.server.routes_cmd import bp as cmd_bp
from bumi_server_high.server.routes_media import bp as media_bp
from bumi_server_high.server.routes_state import bp as state_bp
from bumi_server_high.server.routes_static import bp as static_bp
from bumi_server_high.teach.routes import bp as teach_bp


def create_app() -> Flask:
    app = Flask(__name__)

    @app.before_request
    def _cors_preflight():
        if request.method == "OPTIONS":
            return ("", 204)

    @app.after_request
    def _cors_headers(resp):
        try:
            path = request.path or ""
            if (
                deps.bumi
                and path.startswith("/api/")
                and path not in deps._HTTP_LOG_SKIP
                and request.method != "OPTIONS"
            ):
                deps.bumi._add_log(f"HTTP {request.method} {path} → {resp.status_code}")
        except Exception:
            pass
        origin = request.headers.get("Origin", "")
        if (
            origin in deps.CORS_ORIGINS
            or origin.startswith("http://127.0.0.1:")
            or origin.startswith("http://localhost:")
        ):
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
            resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        return resp

    app.register_blueprint(state_bp)
    app.register_blueprint(cmd_bp)
    app.register_blueprint(media_bp)
    app.register_blueprint(static_bp)
    app.register_blueprint(teach_bp)
    return app
