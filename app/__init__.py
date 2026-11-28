"""Electricity Consumption Tracker - Flask application factory."""
import os

from flask import Flask


def create_app():
    app = Flask(__name__)

    # All secrets come from environment variables (see .env.example).
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY environment variable is not set")

    app.config["DB_HOST"] = os.environ.get("DB_HOST", "localhost")
    app.config["DB_PORT"] = int(os.environ.get("DB_PORT", "3306"))
    app.config["DB_NAME"] = os.environ.get("MYSQL_DATABASE", "")
    app.config["DB_USER"] = os.environ.get("MYSQL_USER", "")
    app.config["DB_PASSWORD"] = os.environ.get("MYSQL_PASSWORD", "")

    from .routes import bp
    app.register_blueprint(bp)

    return app
