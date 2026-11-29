"""Add and list manual electricity readings."""
from datetime import datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, Response, flash, g, redirect, render_template, request,
                   url_for)

from .auth import login_required
from .csvio import MAX_BYTES, parse_csv, to_csv
from .db import execute, get_db, query, transaction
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


SOURCES = ["manual", "simulated", "3d", "3d-office", "3d-factory", "import"]
MAX_ERRORS_SHOWN = 20


def _filters(args):
    """Source and date filters from the query string -> (where, params, filters).

    Always limited to the logged-in user. Invalid values are ignored."""
    where, params = ["r.user_id = %s"], [g.user["id"]]
    source = args.get("source", "")
    if source in SOURCES:
        where.append("r.source = %s")
        params.append(source)
    else:
        source = ""
    dates = {}
    for key in ("from", "to"):
        try:
            dates[key] = datetime.strptime(args.get(key, ""), "%Y-%m-%d").date()
        except ValueError:
            dates[key] = None
    if dates["from"]:
        where.append("r.timestamp >= %s")
        params.append(dates["from"])
    if dates["to"]:
        where.append("r.timestamp < %s")
        params.append(dates["to"] + timedelta(days=1))
    filters = {"source": source,
               "from": dates["from"].isoformat() if dates["from"] else "",
               "to": dates["to"].isoformat() if dates["to"] else ""}
    return " AND ".join(where), params, filters


def _filtered_rows(where, params, limit=None):
    sql = f"""SELECT r.id, r.timestamp, r.kwh, r.source, a.name AS appliance
              FROM readings r
              LEFT JOIN appliances a ON a.id = r.appliance_id
              WHERE {where}
              ORDER BY r.timestamp DESC, r.id DESC"""
    if limit:
        sql += f" LIMIT {int(limit)}"
    return query(sql, params)


@bp.route("/")
@login_required
def list_readings(import_errors=None, status=200):
    where, params, filters = _filters(request.args)
    rows = _filtered_rows(where, params, limit=200)
    totals = query(
        f"SELECT COUNT(*) AS n, COALESCE(SUM(kwh), 0) AS kwh FROM readings r WHERE {where}",
        params, one=True,
    )
    active = {k: v for k, v in filters.items() if v}
    return render_template("readings/list.html", readings=rows, totals=totals,
                           sources=SOURCES, source=filters["source"], filters=filters,
                           active=active, import_errors=import_errors or [],
                           max_mb=MAX_BYTES // (1024 * 1024)), status


@bp.route("/export.csv")
@login_required
def export_csv():
    """Download this user's readings, with the same filters as the page."""
    where, params, filters = _filters(request.args)
    body = to_csv(_filtered_rows(where, params))
    name = "readings"
    if filters["source"]:
        name += "-" + filters["source"]
    if filters["from"] or filters["to"]:
        name += f"-{filters['from'] or 'start'}-to-{filters['to'] or 'now'}"
    return Response(body, mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"',
                             "Cache-Control": "no-store"})


@bp.app_errorhandler(413)
def too_large(error):
    if request.path == url_for("readings.import_csv"):
        flash("Nothing was imported: the file is larger than 1 MB.", "error")
        return redirect(url_for("readings.list_readings"))
    return error


@bp.route("/import", methods=["POST"])
@login_required
def import_csv():
    """All-or-nothing: every row must be valid, otherwise nothing is saved."""
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        flash("Choose a CSV file to import.", "error")
        return redirect(url_for("readings.list_readings"))
    data = upload.stream.read(MAX_BYTES + 1)
    readings, errors = parse_csv(data, local_today())
    if errors:
        shown = errors[:MAX_ERRORS_SHOWN]
        if len(errors) > MAX_ERRORS_SHOWN:
            shown.append(f"...and {len(errors) - MAX_ERRORS_SHOWN} more problems.")
        flash(f"Nothing was imported: {len(errors)} problem{'s' if len(errors) != 1 else ''} "
              "found. Fix the rows below and upload the file again.", "error")
        return list_readings(import_errors=shown, status=400)

    uid = g.user["id"]
    with transaction():
        appliance_ids = {}
        for r in readings:
            name = r["appliance"]
            if name and name not in appliance_ids:
                appliance_ids[name] = get_or_create_appliance(uid, name)
        get_db().cursor().executemany(
            """INSERT INTO readings (user_id, appliance_id, timestamp, kwh, source)
               VALUES (%s, %s, %s, %s, 'import')""",
            [(uid, appliance_ids.get(r["appliance"]), r["timestamp"], r["kwh"])
             for r in readings])
    READINGS_POSTED.labels("import").inc(len(readings))
    total = sum(r["kwh"] for r in readings)
    flash(f"Imported {len(readings)} reading{'s' if len(readings) != 1 else ''} "
          f"({total:.3f} kWh).", "success")
    # Limits are checked for this month only, so an old file doesn't flood alerts.
    today = local_today()
    days = sorted({r["timestamp"].date() for r in readings
                   if (r["timestamp"].year, r["timestamp"].month) == (today.year, today.month)})
    for day in days:
        for msg in check_limits(uid, day):
            flash(msg, "error")
    return redirect(url_for("readings.list_readings", source="import"))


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
