"""Simple CSRF protection: every POST form must send the session's token."""
import hmac
import secrets

from flask import abort, request, session


def csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return session["_csrf_token"]


def _check_csrf():
    if request.method != "POST":
        return
    sent = request.form.get("csrf_token", "")
    expected = session.get("_csrf_token", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Invalid or missing form token. Reload the page and try again.")


def init_app(app):
    app.before_request(_check_csrf)
    app.jinja_env.globals["csrf_token"] = csrf_token
