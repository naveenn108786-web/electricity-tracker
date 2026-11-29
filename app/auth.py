"""Register, login and logout."""
import functools
import re

import pymysql
from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import execute, query
from .metrics import LOGINS, REGISTRATIONS

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8


def validate_registration(name, email, password, confirm):
    """Return a list of error messages (empty list means valid)."""
    errors = []
    if not name or len(name) > 100:
        errors.append("Name is required (max 100 characters).")
    if not EMAIL_RE.match(email or "") or len(email) > 255:
        errors.append("Enter a valid email address.")
    if len(password or "") < MIN_PASSWORD_LENGTH:
        errors.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if password != confirm:
        errors.append("Passwords do not match.")
    return errors


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = query("SELECT id, name, email, role, is_active FROM users WHERE id = %s",
                       (user_id,), one=True)
        if g.user is None or not g.user["is_active"]:  # deleted or deactivated
            g.user = None
            session.clear()


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please log in first.", "error")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @functools.wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard.index"))
    form = {"name": "", "email": ""}
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        form = {"name": name, "email": email}
        errors = validate_registration(name, email, password, confirm)
        if not errors:
            try:
                execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (%s, %s, %s)",
                    (name, email, generate_password_hash(password)),
                )
            except pymysql.err.IntegrityError:
                errors.append("An account with that email already exists.")
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("auth/register.html", form=form), 400
        REGISTRATIONS.inc()
        flash("Account created. You can log in now.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard.index"))
    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = query("SELECT id, password_hash, is_active FROM users WHERE email = %s",
                     (email,), one=True)
        valid = bool(user) and check_password_hash(user["password_hash"], password)
        if valid and not user["is_active"]:
            LOGINS.labels("failure").inc()
            flash("This account has been deactivated. Contact an administrator.", "error")
            return render_template("auth/login.html", email=email), 403
        if valid:
            session.clear()
            session["user_id"] = user["id"]
            LOGINS.labels("success").inc()
            flash("Logged in.", "success")
            nxt = request.args.get("next", "")
            # Only follow local paths, never another site.
            if nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("dashboard.index"))
        LOGINS.labels("failure").inc()
        flash("Wrong email or password.", "error")
        return render_template("auth/login.html", email=email), 401
    return render_template("auth/login.html", email=email)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Logged out.", "success")
    return redirect(url_for("auth.login"))
