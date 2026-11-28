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
        INIT_DB_ON_START=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY environment variable is not set")

    from . import db, security
    db.init_app(app)
    security.init_app(app)

    from .auth import bp as auth_bp
    from .readings import bp as readings_bp
    from .routes import bp as main_bp
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(readings_bp)

    if app.config["INIT_DB_ON_START"]:
        try:
            with app.app_context():
                db.init_db()
        except Exception as exc:  # app still starts; /health shows the problem
            logging.getLogger(__name__).warning("Database init failed: %s", exc)

    return app
