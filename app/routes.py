from flask import Blueprint, g, jsonify, redirect, url_for

from .db import get_connection

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if g.user:
        return redirect(url_for("readings.list_readings"))
    return redirect(url_for("auth.login"))


@bp.route("/health")
def health():
    """Returns 200 when Flask can reach MySQL, 503 otherwise."""
    try:
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT VERSION() AS version")
                row = cur.fetchone()
        finally:
            conn.close()
        return jsonify(status="ok", database="connected",
                       mysql_version=row["version"]), 200
    except Exception as exc:  # report the failure instead of crashing
        return jsonify(status="error", database="unreachable",
                       detail=str(exc)), 503
