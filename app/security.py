"""Simple CSRF protection: every POST form must send the session's token."""
import hmac
import secrets

from flask import abort, jsonify, request, session


def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def _check_csrf():
    if request.method != "POST":
        return
    if request.path.startswith("/api/"):
        # JSON API: the token must come in the X-CSRF-Token header. Browsers
        # can't add custom headers to cross-site requests without CORS
        # permission (which this app never grants), so other sites can't forge it.
        if "user_id" not in session:
            return None  # not logged in: the endpoint answers 401 itself
        sent = request.headers.get("X-CSRF-Token", "")
        expected = session.get("_csrf_token", "")
        if not expected or not hmac.compare_digest(sent, expected):
            return jsonify(error="Missing or invalid X-CSRF-Token header."), 400
        return None
    sent = request.form.get("csrf_token", "")
    expected = session.get("_csrf_token", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Invalid or missing form token. Reload the page and try again.")


def init_app(app):
    app.before_request(_check_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token
