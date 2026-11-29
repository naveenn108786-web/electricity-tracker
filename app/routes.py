from flask import Blueprint, current_app, g, jsonify, redirect, url_for

from .db import get_connection

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    if g.user:
        return redirect(url_for("dashboard.index"))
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
        body = dict(status="error", database="unreachable")
        if not current_app.config["PRODUCTION"]:
            body["detail"] = str(exc)   # never shown publicly in production
        return jsonify(body), 503


@bp.route("/healthz")
def healthz():
    """Health check for Render: 200 when the app can query MySQL, else 503.
    Gives no details, so it is safe to leave public."""
    try:
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        finally:
            conn.close()
        body, status = dict(status="ok", database="up"), 200
    except Exception:
        body, status = dict(status="error", database="down"), 503
    resp = jsonify(body)
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp
