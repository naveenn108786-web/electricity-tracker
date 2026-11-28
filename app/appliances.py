"""Appliance manager and usage limits."""
import pymysql
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, url_for)

from . import usage
from .auth import login_required
from .db import execute, query
from .timeutil import local_today

bp = Blueprint("appliances", __name__, url_prefix="/appliances")


def validate_appliance(form):
    name = (form.get("name") or "").strip()
    room = (form.get("room") or "").strip()
    errors = []
    if not name:
        errors.append("Appliance name is required.")
    if len(name) > 100 or len(room) > 100:
        errors.append("Name and room must be 100 characters or less.")
    return {"name": name, "room": room or None}, errors


def _own_appliance(appliance_id):
    row = query("SELECT id, name, room FROM appliances WHERE id = %s AND user_id = %s",
                (appliance_id, g.user["id"]), one=True)
    if row is None:
        abort(404)
    return row


@bp.route("/")
@login_required
def index():
    uid = g.user["id"]
    start, end, _ = usage.month_bounds(local_today())
    appliances = query(
        """SELECT a.id, a.name, a.room, a.scene,
                  COUNT(r.id) AS readings,
                  COALESCE(SUM(CASE WHEN r.timestamp >= %s AND r.timestamp < %s
                                    THEN r.kwh END), 0) AS month_kwh
           FROM appliances a
           LEFT JOIN readings r ON r.appliance_id = a.id
           WHERE a.user_id = %s
           GROUP BY a.id, a.name, a.room, a.scene
           ORDER BY a.scene IS NULL, a.scene, a.name""",
        (start, end, uid),
    )
    return render_template("appliances/index.html", appliances=appliances,
                           limits=usage.get_limits(uid), form={})


@bp.route("/", methods=["POST"])
@login_required
def add():
    data, errors = validate_appliance(request.form)
    if not errors:
        try:
            execute("INSERT INTO appliances (user_id, name, room) VALUES (%s, %s, %s)",
                    (g.user["id"], data["name"], data["room"]))
            flash(f"Added {data['name']}.", "success")
        except pymysql.err.IntegrityError:
            errors.append(f"You already have an appliance called {data['name']}.")
    for e in errors:
        flash(e, "error")
    return redirect(url_for("appliances.index"))


@bp.route("/<int:appliance_id>/edit", methods=["GET", "POST"])
@login_required
def edit(appliance_id):
    appliance = _own_appliance(appliance_id)
    if request.method == "POST":
        data, errors = validate_appliance(request.form)
        if not errors:
            try:
                execute("UPDATE appliances SET name = %s, room = %s WHERE id = %s AND user_id = %s",
                        (data["name"], data["room"], appliance_id, g.user["id"]))
                flash("Appliance updated.", "success")
                return redirect(url_for("appliances.index"))
            except pymysql.err.IntegrityError:
                errors.append(f"You already have an appliance called {data['name']}.")
        for e in errors:
            flash(e, "error")
        appliance = {**appliance, **data}
        return render_template("appliances/edit.html", appliance=appliance), 400
    return render_template("appliances/edit.html", appliance=appliance)


@bp.route("/<int:appliance_id>/delete", methods=["POST"])
@login_required
def delete(appliance_id):
    appliance = _own_appliance(appliance_id)
    # Readings stay; their appliance becomes empty (ON DELETE SET NULL).
    execute("DELETE FROM appliances WHERE id = %s AND user_id = %s",
            (appliance_id, g.user["id"]))
    flash(f"Deleted {appliance['name']}. Its readings were kept.", "success")
    return redirect(url_for("appliances.index"))


@bp.route("/limits", methods=["POST"])
@login_required
def save_limits():
    data, errors = usage.validate_limits(request.form)
    if errors:
        for e in errors:
            flash(e, "error")
    else:
        usage.save_limits(g.user["id"], data)
        new_alerts = usage.check_limits(g.user["id"], local_today())
        flash("Limits saved.", "success")
        for msg in new_alerts:
            flash(msg, "error")
    return redirect(url_for("appliances.index"))
