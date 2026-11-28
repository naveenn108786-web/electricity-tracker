"""Add and list manual electricity readings."""
from datetime import datetime, time
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, flash, g, redirect, render_template, request,
                   url_for)

from .auth import login_required
from .db import execute, query
from .timeutil import local_today
from .metrics import READINGS_POSTED
from .usage import check_limits

bp = Blueprint("readings", __name__, url_prefix="/readings")

MAX_KWH = Decimal("100000")


def validate_reading(form, today=None):
    """Check the add-reading form.

    Returns (data, errors). data holds clean values when errors is empty.
    """
    today = today or local_today()
    errors = []
    data = {}

    raw_date = (form.get("date") or "").strip()
    try:
        day = datetime.strptime(raw_date, "%Y-%m-%d").date()
        if day > today:
            errors.append("Date can't be in the future.")
    except ValueError:
        day = None
        errors.append("Enter a valid date.")

    raw_time = (form.get("time") or "").strip()
    at = time(0, 0)
    if raw_time:
        try:
            at = datetime.strptime(raw_time, "%H:%M").time()
        except ValueError:
            errors.append("Enter a valid time (HH:MM).")

    raw_kwh = (form.get("kwh") or "").strip()
    try:
        kwh = Decimal(raw_kwh)
        if not kwh.is_finite() or kwh <= 0:
            errors.append("kWh must be greater than 0.")
        elif kwh > MAX_KWH:
            errors.append("kWh looks too large.")
        else:
            data["kwh"] = kwh.quantize(Decimal("0.001"))
    except InvalidOperation:
        errors.append("kWh must be a number.")

    appliance = (form.get("appliance") or "").strip()
    if len(appliance) > 100:
        errors.append("Appliance name is too long (max 100 characters).")

    if day:
        data["timestamp"] = datetime.combine(day, at)
    data["appliance"] = appliance or None
    return data, errors


def get_or_create_appliance(user_id, name, room=None, scene=None):
    row = query("SELECT id FROM appliances WHERE user_id = %s AND name = %s",
                (user_id, name), one=True)
    if row:
        return row["id"]
    return execute("INSERT INTO appliances (user_id, name, room, scene) VALUES (%s, %s, %s, %s)",
                   (user_id, name, room, scene))


SOURCES = ["manual", "simulated", "3d", "3d-office", "3d-factory"]


@bp.route("/")
@login_required
def list_readings():
    source = request.args.get("source", "")
    where, params = "r.user_id = %s", [g.user["id"]]
    if source in SOURCES:
        where += " AND r.source = %s"
        params.append(source)
    else:
        source = ""
    rows = query(
        f"""SELECT r.id, r.timestamp, r.kwh, r.source, a.name AS appliance
            FROM readings r
            LEFT JOIN appliances a ON a.id = r.appliance_id
            WHERE {where}
            ORDER BY r.timestamp DESC, r.id DESC
            LIMIT 200""",
        params,
    )
    totals = query(
        f"SELECT COUNT(*) AS n, COALESCE(SUM(kwh), 0) AS kwh FROM readings r WHERE {where}",
        params, one=True,
    )
    return render_template("readings/list.html", readings=rows, totals=totals,
                           sources=SOURCES, source=source)


@bp.route("/new", methods=["GET", "POST"])
@login_required
def add_reading():
    form = {"date": local_today().isoformat(), "time": "", "kwh": "", "appliance": ""}
    appliances = query("SELECT name FROM appliances WHERE user_id = %s ORDER BY name",
                       (g.user["id"],))
    if request.method == "POST":
        form = {k: request.form.get(k, "") for k in form}
        data, errors = validate_reading(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("readings/new.html", form=form,
                                   appliances=appliances), 400
        appliance_id = None
        if data["appliance"]:
            appliance_id = get_or_create_appliance(g.user["id"], data["appliance"])
        execute(
            """INSERT INTO readings (user_id, appliance_id, timestamp, kwh, source)
               VALUES (%s, %s, %s, %s, 'manual')""",
            (g.user["id"], appliance_id, data["timestamp"], data["kwh"]),
        )
        READINGS_POSTED.labels("manual").inc()
        flash("Reading added.", "success")
        for msg in check_limits(g.user["id"], data["timestamp"].date()):
            flash(msg, "error")
        return redirect(url_for("readings.list_readings"))
    return render_template("readings/new.html", form=form, appliances=appliances)
