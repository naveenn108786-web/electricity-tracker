"""JSON API used by the 3D simulator (and later the simulator script).

Authentication: the normal login session cookie.
CSRF: every POST must send the session's token in the X-CSRF-Token header
(see app/security.py). Pages put the token in <meta name="csrf-token">.

POST /api/readings
    Body: one reading, or {"readings": [ ... up to 50 ... ]}
    A reading: {"kwh": 0.125,                    required, > 0 and <= 100
                "appliance": "Air conditioner",  optional
                "room": "Bedroom",               optional, used when the appliance is new
                "timestamp": "2026-11-28T21:30:00",  optional, default now (local time)
                "source": "3d"}                  optional: "3d" (house, default), "3d-office",
                                                 "3d-factory" or "simulated"
    All readings are checked first; if any is invalid nothing is saved (422).

GET /api/scenes
    The simulator scenes (house, office, factory) and their appliances.

POST /api/scenes/<scene>/start
    Makes sure every appliance of that scene exists in your appliances table,
    tagged with the scene. Existing appliances with the same name are reused
    (never duplicated). Safe to call every time the scene is opened.

GET /api/summary
    Today's and this month's kWh, limits and tariff slabs, so the simulator
    can show the cost of the energy it adds.
"""
import functools
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, g, jsonify, request

from . import usage
from .db import execute, query
from .metrics import READINGS_POSTED
from .readings import get_or_create_appliance
from .scenes import SCENE_SOURCES, SCENES, public_catalog
from .timeutil import local_now, local_today

bp = Blueprint("api", __name__, url_prefix="/api")

API_SOURCES = {"simulated"} | SCENE_SOURCES   # 3d, 3d-office, 3d-factory
SCENE_BY_SOURCE = {scene["source"]: key for key, scene in SCENES.items()}
MAX_BATCH = 50
MAX_KWH_PER_READING = Decimal("100")


def api_login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return jsonify(error="Login required."), 401
        return view(*args, **kwargs)
    return wrapped


def validate_api_reading(item, now):
    """Returns (clean, errors) for one reading dict."""
    errors = []
    if not isinstance(item, dict):
        return None, ["Each reading must be a JSON object."]

    clean = {}
    try:
        kwh = Decimal(str(item.get("kwh")))
        if not kwh.is_finite() or kwh <= 0:
            errors.append("kwh must be greater than 0.")
        elif kwh > MAX_KWH_PER_READING:
            errors.append(f"kwh must be at most {MAX_KWH_PER_READING} per reading.")
        else:
            clean["kwh"] = kwh.quantize(Decimal("0.001"))
            if clean["kwh"] == 0:
                errors.append("kwh is too small (minimum 0.001).")
    except (InvalidOperation, TypeError, ValueError):
        errors.append("kwh must be a number.")

    for field in ("appliance", "room"):
        value = item.get(field)
        if value is not None and not isinstance(value, str):
            errors.append(f"{field} must be a string.")
            value = None
        value = (value or "").strip()
        if len(value) > 100:
            errors.append(f"{field} must be 100 characters or less.")
        clean[field] = value or None

    source = item.get("source", "3d")
    if source not in API_SOURCES:
        errors.append("source must be one of: " + ", ".join(sorted(API_SOURCES)) + ".")
    clean["source"] = source

    raw_ts = item.get("timestamp")
    if raw_ts in (None, ""):
        clean["timestamp"] = now
    else:
        try:
            ts = datetime.fromisoformat(str(raw_ts))
            if ts.tzinfo is not None:
                errors.append("timestamp must be local time without a timezone offset.")
            elif ts > now + timedelta(minutes=5):
                errors.append("timestamp can't be in the future.")
            clean["timestamp"] = ts.replace(microsecond=0)
        except ValueError:
            errors.append("timestamp must be ISO format, e.g. 2026-11-28T21:30:00.")
    return clean, errors


def _summary(user_id):
    today = local_today()
    limits = usage.get_limits(user_id)
    return {
        "today_kwh": float(usage.day_kwh(user_id, today)),
        "month_kwh": float(usage.month_kwh(user_id, today)),
        "daily_limit_kwh": float(limits["daily_kwh"]) if limits["daily_kwh"] else None,
        "monthly_limit_kwh": float(limits["monthly_kwh"]) if limits["monthly_kwh"] else None,
    }


@bp.route("/readings", methods=["POST"])
@api_login_required
def create_readings():
    if not request.is_json:
        return jsonify(error="Send JSON with Content-Type: application/json."), 415
    body = request.get_json(silent=True)
    if body is None:
        return jsonify(error="Body is not valid JSON."), 400

    items = body["readings"] if isinstance(body, dict) and "readings" in body else [body]
    if not isinstance(items, list) or not items:
        return jsonify(error="readings must be a non-empty list."), 422
    if len(items) > MAX_BATCH:
        return jsonify(error=f"At most {MAX_BATCH} readings per request."), 422

    now = local_now().replace(microsecond=0)
    clean, errors = [], []
    for i, item in enumerate(items):
        reading, errs = validate_api_reading(item, now)
        errors += [f"readings[{i}]: {e}" for e in errs] if len(items) > 1 else errs
        clean.append(reading)
    if errors:
        return jsonify(error="Validation failed.", details=errors), 422

    uid = g.user["id"]
    appliance_ids = {}
    for r in clean:
        appliance_id = None
        if r["appliance"]:
            if r["appliance"] not in appliance_ids:
                appliance_ids[r["appliance"]] = get_or_create_appliance(
                    uid, r["appliance"], r["room"], SCENE_BY_SOURCE.get(r["source"]))
            appliance_id = appliance_ids[r["appliance"]]
        execute("""INSERT INTO readings (user_id, appliance_id, timestamp, kwh, source)
                   VALUES (%s, %s, %s, %s, %s)""",
                (uid, appliance_id, r["timestamp"], r["kwh"], r["source"]))

    for r in clean:
        READINGS_POSTED.labels(r["source"]).inc()

    alerts = []
    for day in sorted({r["timestamp"].date() for r in clean}):
        alerts += usage.check_limits(uid, day)

    return jsonify(saved=len(clean),
                   total_kwh=float(sum(r["kwh"] for r in clean)),
                   alerts=alerts,
                   **_summary(uid)), 201


@bp.route("/summary")
@api_login_required
def summary():
    slabs = [{"from_unit": float(s["from_unit"]),
              "to_unit": None if s["to_unit"] is None else float(s["to_unit"]),
              "rate": float(s["rate"])} for s in usage.load_slabs()]
    return jsonify(slabs=slabs, **_summary(g.user["id"]))


@bp.route("/scenes")
@api_login_required
def list_scenes():
    return jsonify(scenes=public_catalog())


@bp.route("/scenes/<scene_key>/start", methods=["POST"])
@api_login_required
def start_scene(scene_key):
    scene = SCENES.get(scene_key)
    if scene is None:
        return jsonify(error=f"Unknown scene '{scene_key}'."), 404
    uid = g.user["id"]
    created = 0
    appliances = []
    for a in scene["appliances"]:
        row = query("SELECT id, scene FROM appliances WHERE user_id = %s AND name = %s",
                    (uid, a["name"]), one=True)
        if row is None:
            appliance_id = execute(
                "INSERT INTO appliances (user_id, name, room, scene) VALUES (%s, %s, %s, %s)",
                (uid, a["name"], a["room"], scene_key))
            created += 1
        else:
            appliance_id = row["id"]
            if row["scene"] is None:  # e.g. made earlier by a manual reading
                execute("UPDATE appliances SET scene = %s WHERE id = %s", (scene_key, appliance_id))
        appliances.append({"profile": None, **a, "appliance_id": appliance_id})
    return jsonify(scene=scene_key, name=scene["name"], source=scene["source"],
                   created=created, appliances=appliances)
