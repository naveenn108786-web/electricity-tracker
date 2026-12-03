"""Usage totals, slab-tariff bill calculation, limits and alerts."""
import calendar
import re
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import pymysql

from .db import execute, query, transaction
from .timeutil import local_now

ZERO = Decimal("0")
MONEY = Decimal("0.01")


# ---------- Bill ----------

def compute_bill(units, slabs):
    """Charge `units` kWh against slabs.

    slabs: list of dicts with from_unit, to_unit (None = no upper end), rate.
    Returns (total, breakdown) where breakdown lists each slab used.
    """
    units = Decimal(units)
    total = ZERO
    breakdown = []
    for slab in sorted(slabs, key=lambda s: s["from_unit"]):
        low = Decimal(slab["from_unit"])
        high = None if slab["to_unit"] is None else Decimal(slab["to_unit"])
        if units <= low:
            break
        used = (units if high is None else min(units, high)) - low
        cost = (used * Decimal(slab["rate"])).quantize(MONEY)
        total += cost
        breakdown.append({"from_unit": low, "to_unit": high,
                          "rate": Decimal(slab["rate"]), "units": used, "cost": cost})
    return total.quantize(MONEY), breakdown


def load_slabs():
    return query("SELECT id, from_unit, to_unit, rate FROM tariff_slabs ORDER BY from_unit")


def validate_slabs(rows):
    """rows: list of (from, to, rate) strings from the form, in order.

    Rules: start at 0, each slab starts where the previous one ended,
    only the last slab may be open-ended (blank "to"), rates >= 0.
    Returns (slabs, errors).
    """
    errors, slabs = [], []
    rows = [r for r in rows if any((v or "").strip() for v in r)]
    if not rows:
        return [], ["Add at least one slab."]
    for i, (raw_from, raw_to, raw_rate) in enumerate(rows, start=1):
        try:
            low = Decimal((raw_from or "").strip())
            high = Decimal(raw_to.strip()) if (raw_to or "").strip() else None
            rate = Decimal((raw_rate or "").strip())
        except InvalidOperation:
            errors.append(f"Slab {i}: from, to and rate must be numbers.")
            continue
        if rate < 0:
            errors.append(f"Slab {i}: rate can't be negative.")
        if high is not None and high <= low:
            errors.append(f"Slab {i}: 'to' must be greater than 'from'.")
        slabs.append({"from_unit": low, "to_unit": high, "rate": rate})
    if errors:
        return slabs, errors
    if slabs[0]["from_unit"] != 0:
        errors.append("The first slab must start at 0.")
    for prev, cur in zip(slabs, slabs[1:]):
        if prev["to_unit"] is None:
            errors.append("Only the last slab can have a blank 'to' (and above).")
            break
        if cur["from_unit"] != prev["to_unit"]:
            errors.append(f"A slab starting at {cur['from_unit']} must start where the "
                          f"previous one ends ({prev['to_unit']}).")
    if slabs[-1]["to_unit"] is not None:
        errors.append("Leave 'to' blank on the last slab so every unit is charged.")
    return slabs, errors


MAX_RATE = Decimal("1000")


def _num(value):
    """100.00 -> '100', 12.50 -> '12.5' (for messages)."""
    return format(value.normalize(), "f")


def validate_tariff_rows(rows):
    """Admin tariff form: rows of (upper limit, rate) strings, in order.

    Each slab starts where the previous one ends (the first at 0). Rules:
    rates > 0, upper limits > 0 and strictly increasing, and only the last
    slab is open-ended (blank upper limit = "and above").
    Returns (slabs, errors); slabs use the from_unit/to_unit/rate shape.
    """
    rows = [r for r in rows if any((v or "").strip() for v in r)]
    if not rows:
        return [], ["Add at least one slab."]
    errors, slabs, low = [], [], ZERO
    last = len(rows)
    for i, (raw_upper, raw_rate) in enumerate(rows, start=1):
        raw_upper, raw_rate = (raw_upper or "").strip(), (raw_rate or "").strip()
        high = rate = None
        try:
            rate = Decimal(raw_rate)
            if not rate.is_finite() or rate <= 0:
                errors.append(f"Slab {i}: rate must be greater than 0.")
            elif rate > MAX_RATE:
                errors.append(f"Slab {i}: rate looks too high (max ₹{MAX_RATE}/kWh).")
        except InvalidOperation:
            errors.append(f"Slab {i}: rate must be a number.")
        if raw_upper:
            try:
                high = Decimal(raw_upper)
                if not high.is_finite() or high <= 0:
                    errors.append(f"Slab {i}: upper limit must be greater than 0.")
                elif high <= low:
                    errors.append(f"Slab {i}: upper limit ({_num(high)}) must be higher than "
                                  f"the previous slab's ({_num(low)}).")
            except InvalidOperation:
                errors.append(f"Slab {i}: upper limit must be a number.")
        elif i != last:
            errors.append(f"Slab {i}: only the last slab can have a blank upper limit.")
        if i == last and raw_upper:
            errors.append("Leave the last slab's upper limit blank so every unit is charged.")
        slabs.append({"from_unit": low, "to_unit": high, "rate": rate})
        if high is not None and high > low:
            low = high
    return slabs, errors


def save_slabs(slabs):
    """Replace the tariff in one transaction, so bills never see half of it."""
    with transaction():
        execute("DELETE FROM tariff_slabs")
        for s in slabs:
            execute("INSERT INTO tariff_slabs (from_unit, to_unit, rate) VALUES (%s, %s, %s)",
                    (s["from_unit"], s["to_unit"], s["rate"]))


# ---------- Totals ----------

def month_bounds(day):
    start = day.replace(day=1)
    days_in_month = calendar.monthrange(day.year, day.month)[1]
    return start, start + timedelta(days=days_in_month), days_in_month


def kwh_between(user_id, start, end):
    """Total kWh for readings with start <= timestamp < end (dates)."""
    row = query("""SELECT COALESCE(SUM(kwh), 0) AS kwh FROM readings
                   WHERE user_id = %s AND timestamp >= %s AND timestamp < %s""",
                (user_id, start, end), one=True)
    return Decimal(row["kwh"])


def day_kwh(user_id, day):
    return kwh_between(user_id, day, day + timedelta(days=1))


def month_kwh(user_id, day):
    start, end, _ = month_bounds(day)
    return kwh_between(user_id, start, end)


def top_appliance(user_id, day):
    start, end, _ = month_bounds(day)
    return query("""SELECT a.name, SUM(r.kwh) AS kwh FROM readings r
                    JOIN appliances a ON a.id = r.appliance_id
                    WHERE r.user_id = %s AND r.timestamp >= %s AND r.timestamp < %s
                    GROUP BY a.id, a.name ORDER BY kwh DESC LIMIT 1""",
                 (user_id, start, end), one=True)


def level(value, limit):
    """green / amber (80%+ of limit) / red (over limit) / None (no limit)."""
    if not limit:
        return None
    if value > limit:
        return "red"
    if value >= Decimal(limit) * Decimal("0.8"):
        return "amber"
    return "green"


# ---------- Limits ----------

def get_limits(user_id):
    row = query("SELECT daily_kwh, monthly_kwh FROM limits WHERE user_id = %s",
                (user_id,), one=True)
    return row or {"daily_kwh": None, "monthly_kwh": None}


def validate_limits(form):
    """Blank = no limit. Returns (data, errors)."""
    data, errors = {}, []
    for field, label in (("daily_kwh", "Daily limit"), ("monthly_kwh", "Monthly limit")):
        raw = (form.get(field) or "").strip()
        if not raw:
            data[field] = None
            continue
        try:
            value = Decimal(raw)
            if not value.is_finite() or value <= 0:
                raise InvalidOperation
            data[field] = value.quantize(Decimal("0.001"))
        except InvalidOperation:
            errors.append(f"{label} must be a number greater than 0 (or blank for no limit).")
    return data, errors


def save_limits(user_id, data):
    execute("""INSERT INTO limits (user_id, daily_kwh, monthly_kwh) VALUES (%s, %s, %s)
               ON DUPLICATE KEY UPDATE daily_kwh = VALUES(daily_kwh),
                                       monthly_kwh = VALUES(monthly_kwh)""",
            (user_id, data["daily_kwh"], data["monthly_kwh"]))


# ---------- Alerts ----------

def _raise_alert(user_id, kind, period, message, used=None, limit=None):
    """Insert an alert unless one already exists for this limit and period."""
    try:
        execute("""INSERT INTO alerts (user_id, kind, period, message, used_kwh, limit_kwh,
                                       created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (user_id, kind, period, message, used, limit, local_now()))
        from .metrics import ALERTS_FIRED
        ALERTS_FIRED.labels(kind).inc()
        return message
    except pymysql.err.IntegrityError:
        return None


def check_limits(user_id, day):
    """Call after adding readings for `day`. Returns new alert messages."""
    limits = get_limits(user_id)
    new = []
    if limits["daily_kwh"]:
        used = day_kwh(user_id, day)
        if used > limits["daily_kwh"]:
            new.append(_raise_alert(
                user_id, "daily", day.isoformat(),
                f"Daily limit crossed on {day.strftime('%d %b %Y')}: "
                f"{used:.2f} kWh used (limit {limits['daily_kwh']:.2f} kWh).",
                used, limits["daily_kwh"]))
    if limits["monthly_kwh"]:
        used = month_kwh(user_id, day)
        if used > limits["monthly_kwh"]:
            new.append(_raise_alert(
                user_id, "monthly", day.strftime("%Y-%m"),
                f"Monthly limit crossed for {day.strftime('%B %Y')}: "
                f"{used:.2f} kWh used (limit {limits['monthly_kwh']:.2f} kWh).",
                used, limits["monthly_kwh"]))
    return [m for m in new if m]


def unseen_alerts(user_id):
    return query("""SELECT id, kind, message, created_at FROM alerts
                    WHERE user_id = %s AND seen = FALSE
                    ORDER BY created_at DESC, id DESC""", (user_id,))


_NUMBERS = re.compile(r"([\d.]+) kWh used \(limit ([\d.]+) kWh\)")


def all_alerts(user_id):
    """Every alert of this user, newest first, with used and limit kWh.

    Alerts saved before the numbers had their own columns get them back
    from the message text.
    """
    rows = query("""SELECT id, kind, period, message, used_kwh, limit_kwh, created_at, seen
                    FROM alerts WHERE user_id = %s
                    ORDER BY created_at DESC, id DESC""", (user_id,))
    for row in rows:
        if row["used_kwh"] is None or row["limit_kwh"] is None:
            match = _NUMBERS.search(row["message"])
            if match:
                row["used_kwh"], row["limit_kwh"] = (Decimal(match.group(1)),
                                                     Decimal(match.group(2)))
        if row["used_kwh"] is not None and row["limit_kwh"] is not None:
            row["over_kwh"] = row["used_kwh"] - row["limit_kwh"]
        else:
            row["over_kwh"] = None
        row["period_label"] = _period_label(row["kind"], row["period"])
    return rows


def _period_label(kind, period):
    """'2026-12-02' -> '02 Dec 2026', '2026-12' -> 'December 2026'."""
    from datetime import datetime
    try:
        if kind == "daily":
            return datetime.strptime(period, "%Y-%m-%d").strftime("%d %b %Y")
        return datetime.strptime(period, "%Y-%m").strftime("%B %Y")
    except ValueError:
        return period


def mark_seen(user_id, alert_id=None):
    if alert_id is None:
        execute("UPDATE alerts SET seen = TRUE WHERE user_id = %s", (user_id,))
    else:
        execute("UPDATE alerts SET seen = TRUE WHERE user_id = %s AND id = %s",
                (user_id, alert_id))

