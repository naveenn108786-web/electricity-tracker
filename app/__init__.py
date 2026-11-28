"""Electricity Consumption Tracker - Flask application factory."""
import logging
import os

from flask import Flask


def create_app(test_config=None):
    app = Flask(__name__)

    # All secrets come from environment variables (see .env.example).
    app.config.update(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DB_HOST=os.environ.get("DB_HOST", "localhost"),
        DB_PORT=int(os.environ.get("DB_PORT", "3306")),
        DB_NAME=os.environ.get("MYSQL_DATABASE", ""),
        DB_USER=os.environ.get("MYSQL_USER", ""),
        DB_PASSWORD=os.environ.get("MYSQL_PASSWORD", ""),
        APP_TIMEZONE=os.environ.get("APP_TIMEZONE", "Asia/Kolkata"),
        INIT_DB_ON_START=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY environment variable is not set")

    from . import db, metrics, security
    metrics.init_app(app)   # first, so request timing covers the other hooks
    db.init_app(app)
    security.init_app(app)

    from .api import bp as api_bp
    from .appliances import bp as appliances_bp
    from .auth import bp as auth_bp
    from .dashboard import bp as dashboard_bp
    from .readings import bp as readings_bp
    from .simulator import bp as simulator_bp
    from .routes import bp as main_bp
    from .tariff import bp as tariff_bp
    for blueprint in (main_bp, auth_bp, dashboard_bp, readings_bp,
                      appliances_bp, tariff_bp, api_bp, simulator_bp):
        app.register_blueprint(blueprint)

    if app.config["INIT_DB_ON_START"]:
        try:
            with app.app_context():
                db.init_db()
        except Exception as exc:  # app still starts; /health shows the problem
            logging.getLogger(__name__).warning("Database init failed: %s", exc)

    return app
