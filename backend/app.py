import logging
import os
import sys
from flask import Flask, send_from_directory, jsonify, request
from flask_cors import CORS

# Add backend directory to sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config import (
    get_allowed_origins,
    get_cookie_secure,
    get_env_mode,
    get_secret_key,
)
from database.db import init_db
from database.seed_data import seed
from routes.auth import auth_bp
from routes.admin import admin_bp
from routes.dashboard import dashboard_bp
from routes.workers import (
    workers_bp,
    get_attendance,
    mark_single_attendance,
    mark_bulk_attendance,
    get_attendance_stats,
    get_payments,
    record_payment,
    get_payroll_overview,
)
from routes.birds import birds_bp
from routes.eggs import eggs_bp
from routes.raw_materials import raw_materials_bp
from routes.feed import feed_bp
from routes.finance import finance_bp
from routes.reports import reports_bp
from routes.sync import sync_bp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("rvks_web")

FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend"))


def _configure_app(flask_app: Flask) -> None:
    secret_key = get_secret_key()  # Fails closed if missing or weak
    flask_app.config.update(
        SECRET_KEY=secret_key,
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,  # 2 MB request body cap
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=get_cookie_secure(),
    )
    allowed_origins = get_allowed_origins()
    if allowed_origins:
        CORS(
            flask_app,
            resources={r"/api/*": {"origins": allowed_origins}},
            supports_credentials=True,
            allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"],
            methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        )


app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
_configure_app(app)

# Register API Blueprints (All Admin Protected except /api/auth/login)
app.register_blueprint(auth_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(dashboard_bp)
app.register_blueprint(workers_bp)
app.register_blueprint(birds_bp)
app.register_blueprint(eggs_bp)
app.register_blueprint(raw_materials_bp)
app.register_blueprint(raw_materials_bp, url_prefix="/api/materials", name="materials")
app.register_blueprint(feed_bp)
app.register_blueprint(finance_bp)
app.register_blueprint(reports_bp)
app.register_blueprint(sync_bp)


@app.after_request
def apply_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "font-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self';",
    )
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
    return response


# Top-level API aliases for Attendance, Payments & Payroll
@app.route("/api/attendance", methods=["GET", "POST"])
def api_attendance_alias():
    if request.method == "GET":
        return get_attendance()
    return mark_single_attendance()


@app.route("/api/attendance/bulk", methods=["POST"])
def api_attendance_bulk_alias():
    return mark_bulk_attendance()


@app.route("/api/attendance/stats", methods=["GET"])
def api_attendance_stats_alias():
    return get_attendance_stats()


@app.route("/api/payments", methods=["GET", "POST"])
def api_payments_alias():
    if request.method == "GET":
        return get_payments()
    return record_payment()


@app.route("/api/payroll", methods=["GET"])
def api_payroll_alias():
    return get_payroll_overview()


@app.route("/")
def serve_index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:path>")
def serve_static(path):
    if path.startswith("api/"):
        return jsonify({"error": "API endpoint not found"}), 404
    # Reject dotfiles / hidden segments and path traversal attempts
    parts = path.replace("\\", "/").split("/")
    if any(p.startswith(".") or p == ".." for p in parts):
        return jsonify({"error": "Resource not found"}), 404
    resolved = os.path.abspath(os.path.join(FRONTEND_DIR, path))
    if not resolved.startswith(FRONTEND_DIR + os.sep):
        return jsonify({"error": "Resource not found"}), 404
    if os.path.isfile(resolved):
        return send_from_directory(FRONTEND_DIR, path)
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.errorhandler(400)
def bad_request(_e):
    return jsonify({"error": "Bad request"}), 400


@app.errorhandler(404)
def not_found(_e):
    return jsonify({"error": "Resource not found"}), 404


@app.errorhandler(413)
def payload_too_large(_e):
    return jsonify({"error": "Request payload is too large"}), 413


@app.errorhandler(500)
def server_error(e):
    logger.exception("Unhandled internal server error: %s", type(e).__name__)
    return jsonify({"error": "Internal server error"}), 500


def create_app():
    _configure_app(app)
    init_db()
    seed()
    return app


if __name__ == "__main__":
    init_db()
    seed()
    port = int(os.environ.get("PORT", 5000))
    host = os.environ.get("RVKS_BIND_HOST", "127.0.0.1")
    print("=" * 60)
    print(f"  RVKS WEB - Poultry Farm Management System ({get_env_mode()})")
    print(f"  Server listening at: http://{host}:{port}")
    print("=" * 60)
    app.run(host=host, port=port, debug=False)
