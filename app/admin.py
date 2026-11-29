"""Admin area: site overview, user management and the tariff editor.

Every route needs an admin account (role = 'admin'); everyone else gets 403.
"""
from datetime import timedelta
from decimal import Decimal

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import usage
from .auth import admin_required
from .db import execute, query
from .timeutil import local_today

bp = Blueprint("admin", __name__, url_prefix="/admin")


def site_stats(today):
    users = query("""SELECT COUNT(*) AS total, COALESCE(SUM(role = 'admin'), 0) AS admins,
                            COALESCE(SUM(is_active = FALSE), 0) AS inactive
                     FROM users""", one=True)
    readings = query("SELECT COUNT(*) AS n, COALESCE(SUM(kwh), 0) AS kwh FROM readings", one=True)
    alerts = query("""SELECT COUNT(*) AS n FROM alerts
                      WHERE created_at >= %s AND created_at < %s""",
                   (today, today + timedelta(days=1)), one=True)
    return {"users": int(users["total"]), "admins": int(users["admins"]),
            "inactive": int(users["inactive"]), "readings": int(readings["n"]),
            "kwh": Decimal(readings["kwh"]), "alerts_today": int(alerts["n"])}


@bp.route("/")
@admin_required
def index():
    today = local_today()
    by_source = query("""SELECT source, COUNT(*) AS n, SUM(kwh) AS kwh FROM readings
                         GROUP BY source ORDER BY kwh DESC""")
    return render_template("admin/index.html", stats=site_stats(today), today=today,
                           by_source=by_source)


def _users():
    return query("""SELECT u.id, u.name, u.email, u.role, u.is_active, u.created_at,
                           COUNT(r.id) AS readings
                    FROM users u LEFT JOIN readings r ON r.user_id = u.id
                    GROUP BY u.id, u.name, u.email, u.role, u.is_active, u.created_at
                    ORDER BY u.created_at, u.id""")


@bp.route("/users")
@admin_required
def users():
    return render_template("admin/users.html", users=_users())


def _target(user_id):
    return query("SELECT id, name, role, is_active FROM users WHERE id = %s",
                 (user_id,), one=True)


def _refuse(message):
    flash(message, "error")
    return render_template("admin/users.html", users=_users()), 400


@bp.route("/users/<int:user_id>/admin", methods=["POST"])
@admin_required
def set_admin(user_id):
    user = _target(user_id)
    if user is None:
        return _refuse("That user doesn't exist.")
    make_admin = request.form.get("admin") == "1"
    if user["id"] == g.user["id"] and not make_admin:
        return _refuse("You can't remove your own admin rights. Ask another admin.")
    execute("UPDATE users SET role = %s WHERE id = %s",
            ("admin" if make_admin else "user", user_id))
    flash(f"{user['name']} is {'now an admin' if make_admin else 'no longer an admin'}.",
          "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/active", methods=["POST"])
@admin_required
def set_active(user_id):
    user = _target(user_id)
    if user is None:
        return _refuse("That user doesn't exist.")
    active = request.form.get("active") == "1"
    if user["id"] == g.user["id"] and not active:
        return _refuse("You can't deactivate your own account.")
    execute("UPDATE users SET is_active = %s WHERE id = %s", (active, user_id))
    flash(f"{user['name']} has been {'reactivated' if active else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/tariff", methods=["GET", "POST"])
@admin_required
def tariff():
    if request.method == "POST":
        rows = list(zip(request.form.getlist("to_unit"), request.form.getlist("rate")))
        slabs, errors = usage.validate_tariff_rows(rows)
        if errors:
            for e in errors:
                flash(e, "error")
            form_rows = [{"to_unit": u, "rate": r} for u, r in rows]
            return render_template("admin/tariff.html", rows=form_rows), 400
        usage.save_slabs(slabs)
        flash("Tariff saved. Bills now use the new rates.", "success")
        return redirect(url_for("admin.tariff"))
    rows = [{"to_unit": "" if s["to_unit"] is None else f"{s['to_unit']:g}",
             "rate": f"{s['rate']:.2f}"} for s in usage.load_slabs()]
    return render_template("admin/tariff.html", rows=rows)
