
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from flask import Flask, current_app, jsonify, request, session
from flask_cors import CORS
from flask_wtf.csrf import CSRFError, CSRFProtect, generate_csrf
from werkzeug.exceptions import HTTPException

from config import get_app_env, get_bool_env, get_mysql_config, get_secret_key
from database import get_db_connection
from routes.auth import auth
from routes.activity_log_routes import activity_log_bp
from routes.calendar_routes import calendar_bp
from routes.company_routes import company_bp
from routes.company_email_routes import company_email_bp
from routes.dashboard_routes import dashboard_bp
from routes.employee_routes import employee_bp
from routes.item_routes import item_bp
from routes.recipient_routes import recipient_bp
from routes.reminder_log_routes import reminder_log_bp
from routes.scheduler_routes import scheduler_bp
from routes.settings_routes import settings_bp
from routes.renewal_routes import renewal_bp
from routes.slack_routes import slack_bp
from models.slack_service import SlackConfigurationError, get_slack_configuration

DEVELOPMENT_CORS_ORIGINS = [
    "http://127.0.0.1:5173",
]
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
EMPLOYEE_API_PATHS = {"/api/employees"}


def get_cors_origins(app_env):
    configured_origins = os.getenv("CORS_ORIGINS", "").strip()

    if not configured_origins:
        if app_env == "production":
            raise RuntimeError(
                "CORS_ORIGINS must be configured with the production frontend origin."
            )
        return DEVELOPMENT_CORS_ORIGINS

    origins = [
        origin.strip().rstrip("/")
        for origin in configured_origins.split(",")
        if origin.strip()
    ]

    if not origins or any("*" in origin for origin in origins):
        raise RuntimeError("CORS_ORIGINS must contain explicit origins, not '*'.")

    for origin in origins:
        parsed_origin = urlsplit(origin)
        if (
            parsed_origin.scheme not in {"http", "https"}
            or not parsed_origin.netloc
            or parsed_origin.username
            or parsed_origin.password
            or parsed_origin.path not in {"", "/"}
            or parsed_origin.query
            or parsed_origin.fragment
        ):
            raise RuntimeError("CORS_ORIGINS entries must be valid HTTP origins.")

        if app_env == "production" and (
            parsed_origin.scheme != "https"
            or parsed_origin.hostname in {"localhost", "127.0.0.1"}
        ):
            raise RuntimeError(
                "Production CORS_ORIGINS must use HTTPS and a non-localhost host."
            )

    return origins


def create_app():
    app_env = get_app_env()
    secret_key = get_secret_key()
    get_mysql_config()
    scheduler_startup_at = datetime.now(timezone.utc)

    if app_env == "production":
        same_site = "None"
    else:
        same_site = os.getenv(
            "SESSION_COOKIE_SAMESITE",
            "Lax",
        ).strip()
    if same_site not in {"Lax", "Strict", "None"}:
        raise RuntimeError(
            "SESSION_COOKIE_SAMESITE must be Lax, Strict, or None."
        )

    secure_cookie = app_env == "production"
    if same_site == "None" and not secure_cookie:
        raise RuntimeError(
            "SameSite=None requires production mode and HTTPS-secure cookies."
        )

    app = Flask(__name__)
    app.config["SCHEDULER_STARTUP_AT_UTC"] = scheduler_startup_at
    app.config.update(
        SECRET_KEY=secret_key,
        APP_ENV=app_env,
        BACKGROUND_SCHEDULER_ENABLED=get_bool_env(
            "BACKGROUND_SCHEDULER_ENABLED",
            True,
        ),
        DEBUG=app_env == "development" and get_bool_env("FLASK_DEBUG", False),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=secure_cookie,
        SESSION_COOKIE_SAMESITE=same_site,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=1),
        WTF_CSRF_HEADERS=["X-CSRFToken"],
        WTF_CSRF_METHODS=["POST", "PUT", "PATCH", "DELETE"],
        WTF_CSRF_TIME_LIMIT=3600,
    )

    try:
        slack_enabled = get_slack_configuration().enabled
    except SlackConfigurationError:
        app.logger.error(
            "Slack outbound delivery is disabled because SLACK_ENABLED is invalid."
        )
        raise
    app.logger.warning(
        "Effective Slack outbound delivery is %s.",
        "ENABLED" if slack_enabled else "DISABLED",
    )

    CORS(
        app,
        supports_credentials=True,
        origins=get_cors_origins(app_env),
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRFToken"],
    )

    @app.before_request
    def require_admin_for_employee_writes():
        is_employee_api = (
            request.path in EMPLOYEE_API_PATHS
            or request.path.startswith("/api/employees/")
        )
        if (
            is_employee_api
            and request.method in UNSAFE_METHODS
            and session.get("admin_id") is None
        ):
            return jsonify({"message": "Authentication required."}), 401

    csrf = CSRFProtect()
    csrf.init_app(app)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_error):
        return jsonify({
            "success": False,
            "code": "csrf_failed",
            "message": "CSRF token missing or invalid.",
        }), 400

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):
        if isinstance(error, HTTPException):
            return error

        current_app.logger.error(
            "Unhandled request error (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "An unexpected server error occurred.",
        }), 500

    @app.get("/")
    def home():
        return "Reminder Management Backend is Running!"

    @app.get("/api/csrf-token")
    def csrf_token():
        response = jsonify({"csrf_token": generate_csrf()})
        response.headers["Cache-Control"] = "no-store"
        return response

    app.register_blueprint(auth, url_prefix="/api/auth")
    app.register_blueprint(activity_log_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(company_bp)
    app.register_blueprint(company_email_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(employee_bp)
    app.register_blueprint(item_bp)
    app.register_blueprint(recipient_bp)
    app.register_blueprint(reminder_log_bp)
    app.register_blueprint(scheduler_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(renewal_bp)
    app.register_blueprint(slack_bp)

    if app.config["BACKGROUND_SCHEDULER_ENABLED"]:
        from models.scheduler_worker import start_background_scheduler

        start_background_scheduler(app)
        app.logger.info("Automatic Slack scheduler startup is enabled.")
    else:
        app.logger.info("Automatic Slack scheduler startup is disabled.")

    if app_env == "development":
        @app.get("/test-db")
        def test_database():
            connection = get_db_connection()
            if connection is None:
                return jsonify({"status": "unavailable"}), 503

            connection.close()
            return jsonify({"status": "connected"}), 200

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))

    if app.config["APP_ENV"] == "production":
        from waitress import serve

        serve(app, host=os.getenv("HOST", "0.0.0.0"), port=port)
    else:
        app.run(
            host="127.0.0.1",
            port=port,
            debug=app.config["DEBUG"],
        )
