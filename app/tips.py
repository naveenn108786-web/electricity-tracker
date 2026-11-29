"""Energy-saving tips built from the user's own numbers.

Simple, explainable rules (no AI). gather_stats() reads the database;
build_tips() is a pure function of those numbers, so it is easy to test.
Each rule yields at most one tip with a priority; the dashboard shows the
three most important ones.
"""
from datetime import timedelta
from decimal import Decimal

from . import usage
from .db import query

PEAK_START, PEAK_END = 18, 22        # evening peak, 6 PM to 10 PM
PEAK_SHARE_WARN = Decimal("0.35")    # warn when 35%+ of usage is at peak
NEAR_LIMIT = Decimal("0.8")          # "close to the limit" = 80%+
CHANGE = Decimal("0.10")             # month-on-month change worth mentioning
ZERO = Decimal("0")


def gather_stats(user_id, today):
    """All the numbers the tip rules need, for one user."""
    start, end, days_in_month = usage.month_bounds(today)
    tomorrow = today + timedelta(days=1)
    month_kwh = usage.kwh_between(user_id, start, tomorrow)

    # Same days of last month (1st .. today's day number) for a fair comparison.
    prev_end = start
    prev_start = (start - timedelta(days=1)).replace(day=1)
    prev_days = (prev_end - prev_start).days
    prev_same = usage.kwh_between(user_id, prev_start,
                                  prev_start + timedelta(days=min(today.day, prev_days)))

    peak = query("""SELECT COALESCE(SUM(kwh), 0) AS kwh FROM readings
                    WHERE user_id = %s AND timestamp >= %s AND timestamp < %s
                      AND HOUR(timestamp) >= %s AND HOUR(timestamp) < %s""",
                 (user_id, start, tomorrow, PEAK_START, PEAK_END), one=True)

    # Top appliance this month, with its rated power from the appliance
    # catalog (scene_appliances) when the name is known there; the same
    # scene is preferred if two scenes use the name.
    top = query("""SELECT a.name, SUM(r.kwh) AS kwh,
                          (SELECT sa.watts FROM scene_appliances sa
                             JOIN scenes s ON s.id = sa.scene_id
                            WHERE sa.name = a.name
                            ORDER BY s.scene_key = a.scene DESC LIMIT 1) AS watts
                   FROM readings r JOIN appliances a ON a.id = r.appliance_id
                   WHERE r.user_id = %s AND r.timestamp >= %s AND r.timestamp < %s
                   GROUP BY a.id, a.name, a.scene ORDER BY kwh DESC LIMIT 1""",
                (user_id, start, tomorrow), one=True)
    limits = usage.get_limits(user_id)
    return {
        "today": today,
        "days_in_month": days_in_month,
        "today_kwh": usage.day_kwh(user_id, today),
        "month_kwh": month_kwh,
        "prev_same_kwh": prev_same,
        "peak_kwh": Decimal(peak["kwh"]),
        "top": None if not top else {
            "name": top["name"], "kwh": Decimal(top["kwh"]),
            "rated_kw": None if top["watts"] is None else Decimal(top["watts"]) / 1000},
        "daily_limit": limits["daily_kwh"],
        "monthly_limit": limits["monthly_kwh"],
        "slabs": usage.load_slabs(),
    }


def _pct(part, whole):
    return int((Decimal(part) / Decimal(whole) * 100).quantize(Decimal("1"))) if whole else 0


def saving_from_top(stats):
    """kWh and ₹ saved this month by running the top appliance 1 hour less a day.

    kWh per hour = the appliance's rated power in kW (1.5 kW for 1 hour =
    1.5 kWh), times the days in the month, but never more than the appliance
    actually used this month. The ₹ figure uses the real slab tariff:
    bill(projected month) - bill(projected month - saving), so it is priced
    at the slab the saving comes off. Returns None when the rated power isn't
    known.
    """
    top = stats["top"]
    if not top or not top.get("rated_kw") or stats["month_kwh"] <= 0:
        return None
    full = top["rated_kw"] * stats["days_in_month"]
    saved_kwh = min(full, top["kwh"])
    projected_total = stats["month_kwh"] / stats["today"].day * stats["days_in_month"]
    before, _ = usage.compute_bill(projected_total, stats["slabs"])
    after, _ = usage.compute_bill(max(projected_total - saved_kwh, ZERO), stats["slabs"])
    return {"rated_kw": top["rated_kw"], "kwh": saved_kwh, "capped": saved_kwh < full,
            "money": before - after}


def build_tips(stats, limit=3):
    """Return up to `limit` tips: dicts with kind (warn/good/info), title, text, why."""
    tips = []   # (priority, tip); higher priority shows first
    month, month_name = stats["month_kwh"], stats["today"].strftime("%B")

    def add(priority, kind, title, text, why):
        tips.append((priority, {"kind": kind, "title": title, "text": text, "why": why}))

    # 1. Close to (or over) a limit.
    for label, used, limit_value, period in (
            ("daily", stats["today_kwh"], stats["daily_limit"], "today"),
            ("monthly", month, stats["monthly_limit"], "this month")):
        if not limit_value:
            continue
        limit_value = Decimal(limit_value)
        if used > limit_value:
            add(100, "warn", f"Over your {label} limit",
                f"You've used {used:.2f} kWh {period}, {used - limit_value:.2f} kWh over your "
                f"{limit_value:.2f} kWh limit.",
                f"{_pct(used, limit_value)}% of your {label} limit.")
        elif used >= limit_value * NEAR_LIMIT:
            add(90, "warn", f"Close to your {label} limit",
                f"{used:.2f} of {limit_value:.2f} kWh used {period}. Only "
                f"{limit_value - used:.2f} kWh left before you cross it.",
                f"{_pct(used, limit_value)}% of your {label} limit (tips start at 80%).")

    # 2. Top appliance, with the 1-hour-a-day saving from its rated power.
    top = stats["top"]
    saving = saving_from_top(stats)
    if saving and saving["money"] > 0:
        kw, days = saving["rated_kw"], stats["days_in_month"]
        why = f"Rated {kw:g} kW × 1 hour × {days} days = {kw * days:.1f} kWh"
        why += (f", capped at the {top['kwh']:.2f} kWh it actually used this month"
                if saving["capped"] else "")
        add(80, "info", f"Cut {top['name']} by 1 hour a day",
            f"{top['name']} is your biggest user in {month_name}: {top['kwh']:.2f} kWh "
            f"({_pct(top['kwh'], month)}% of the month). One hour less a day saves about "
            f"{saving['kwh']:.1f} kWh, or ₹{saving['money']:,.0f}, this month.",
            why + "; priced with your slab tariff.")
    elif top and month > 0:
        add(75, "info", f"{top['name']} uses the most",
            f"{top['name']} is your biggest user in {month_name}: {top['kwh']:.2f} kWh "
            f"({_pct(top['kwh'], month)}% of the month). Using it less, or at a lower "
            "setting, makes the biggest difference to your bill.",
            f"No rated power is on record for {top['name']} (only the 3D simulator's "
            "appliances have one), so no saving is estimated.")

    # 3. Evening peak.
    if month > 0:
        share = stats["peak_kwh"] / month
        if share >= PEAK_SHARE_WARN:
            add(70, "warn", "Shift use away from 6–10 PM",
                f"{_pct(stats['peak_kwh'], month)}% of your usage this month was in the evening peak. "
                "Run the washing machine, geyser or pump earlier in the day where you can.",
                "Share of this month's kWh with a timestamp between 18:00 and 22:00.")
        elif stats["peak_kwh"] > 0:
            add(20, "good", "Good peak-hour habits",
                f"Only {_pct(stats['peak_kwh'], month)}% of your usage was between 6 and 10 PM, "
                "when the grid is busiest. Keep it up.",
                "Share of this month's kWh with a timestamp between 18:00 and 22:00.")

    # 4. This month vs the same days last month.
    prev = stats["prev_same_kwh"]
    if prev > 0 and month > 0:
        change = (month - prev) / prev
        days = stats["today"].day
        if change >= CHANGE:
            add(60, "warn", f"Up {_pct(month - prev, prev)}% on last month",
                f"{month:.2f} kWh in the first {days} days of {month_name}, against "
                f"{prev:.2f} kWh in the same days last month.",
                "Same number of days in both months, so the comparison is fair.")
        elif change <= -CHANGE:
            add(50, "good", f"Down {_pct(prev - month, prev)}% on last month",
                f"{month:.2f} kWh in the first {days} days of {month_name}, against "
                f"{prev:.2f} kWh in the same days last month. Nice work.",
                "Same number of days in both months, so the comparison is fair.")

    # 5. No monthly limit yet: suggest one from the current pace.
    if not stats["monthly_limit"] and month > 0:
        pace = month / stats["today"].day * stats["days_in_month"]
        suggested = (pace * Decimal("0.9")).quantize(Decimal("1"))
        if suggested > 0:
            add(40, "info", "Set a monthly limit",
                f"At this pace you'll use about {pace:.0f} kWh in {month_name}. A limit of "
                f"{suggested} kWh (10% less) would warn you before the bill does.",
                "Daily average so far × days in the month, minus 10%.")

    # Fallbacks for new accounts with little data.
    if month == 0:
        add(30, "info", "Add your first readings",
            "Log a meter reading or run the 3D simulator for a few minutes. Tips appear once "
            "there is usage to look at.", "No readings recorded this month yet.")
    if not stats["top"] and month > 0:
        add(30, "info", "Name your appliances",
            "Readings with an appliance name let the tracker show which device costs the most.",
            "None of this month's readings has an appliance.")
    add(10, "info", "Fans and LEDs are cheap, ACs are not",
        "A 1.5-ton AC draws about 1,500 W, a ceiling fan about 75 W. Each degree higher on the "
        "AC thermostat saves roughly 6% of its power.", "General guidance, not from your data.")
    add(5, "info", "Switch off at the wall",
        "TVs, set-top boxes and chargers on standby keep drawing power all day. Switching them "
        "off at the plug can save a few kWh a month.", "General guidance, not from your data.")

    tips.sort(key=lambda t: -t[0])
    return [t for _, t in tips[:limit]]
