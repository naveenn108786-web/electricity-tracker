"""Electricity Consumption Tracker - Flask application factory."""
import logging
import os

from flask import Flask


def _env(*names, default=""):
    """First non-empty environment variable out of `names`."""
    for name in names:
        value = os.environ.get(name)
        if value:
            return value
    return default


def _flag(name, default=False):
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def is_production():
    """True on Render (it sets RENDER=true) or when APP_ENV=production."""
    return _flag("RENDER") or os.environ.get("APP_ENV", "").lower() == "production"


def create_app(test_config=None):
    app = Flask(__name__)
    production = is_production()

    # All secrets come from environment variables (see .env.example).
    # DB_NAME / DB_USER / DB_PASSWORD are used for an external database
    # (Render); docker compose sets the MYSQL_* names instead.
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DB_HOST=_env("DB_HOST", default="localhost"),
        DB_PORT=int(_env("DB_PORT", default="3306")),
        DB_NAME=_env("DB_NAME", "MYSQL_DATABASE"),
        DB_USER=_env("DB_USER", "MYSQL_USER"),
        DB_PASSWORD=_env("DB_PASSWORD", "MYSQL_PASSWORD"),
        DB_SSL=_flag("DB_SSL"),
        DB_SSL_CA=os.environ.get("DB_SSL_CA", ""),   # PEM text or a file path
        METRICS_TOKEN=os.environ.get("METRICS_TOKEN", ""),
        APP_TIMEZONE=os.environ.get("APP_TIMEZONE", "Asia/Kolkata"),
        PRODUCTION=production,
        INIT_DB_ON_START=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Cookies only over HTTPS when deployed (Render serves HTTPS).
        SESSION_COOKIE_SECURE=_flag("SESSION_COOKIE_SECURE", default=production),
        PREFERRED_URL_SCHEME="https" if production else "http",
        # Hard cap on any request body (CSV uploads are limited to 1 MB;
        # the extra room lets the app explain that limit instead of a bare 413).
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        DEBUG=False,
    )
    if test_config:
        app.config.update(test_config)

    secret = app.config["SECRET_KEY"]
    if not secret:
        raise RuntimeError("SECRET_KEY environment variable is not set")
    if app.config["PRODUCTION"] and (len(secret) < 32 or secret.startswith("change-me")):
        raise RuntimeError("SECRET_KEY is too weak for production: use 32+ random characters")

    if app.config["PRODUCTION"]:
        # Render's proxy terminates HTTPS; trust its X-Forwarded-* headers
        # (one hop) so url_for() and redirects use https.
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    from . import db, metrics, security
    metrics.init_app(app)   # first, so request timing covers the other hooks
    db.init_app(app)
    security.init_app(app)

    from .admin import bp as admin_bp
    from .alerts import bp as alerts_bp
    from .api import bp as api_bp
    from .appliances import bp as appliances_bp
    from .auth import bp as auth_bp
    from .dashboard import bp as dashboard_bp
    from .history import bp as history_bp
    from .readings import bp as readings_bp
    from .simulator import bp as simulator_bp
    from .routes import bp as main_bp
    from .tariff import bp as tariff_bp
    for blueprint in (main_bp, auth_bp, dashboard_bp, readings_bp,
                      appliances_bp, tariff_bp, api_bp, simulator_bp, admin_bp,
                      history_bp, alerts_bp):
        app.register_blueprint(blueprint)

    if app.config["INIT_DB_ON_START"]:
        # Creates any missing tables. If the database isn't reachable yet
        # (e.g. a free cloud DB waking up), the app still starts and
        # db.ensure_schema() retries on later requests.
        try:
            with app.app_context():
                db.init_db()
            app.extensions["schema_ready"] = True
        except Exception as exc:  # /healthz shows the problem
            logging.getLogger(__name__).warning("Database init failed: %s", exc)

    return app
