"""Month-by-month numbers for the Bill history page and the dashboard charts.
Every query is limited to one user."""
from datetime import date, timedelta
from decimal import Decimal

from . import usage
from .db import query

ZERO = Decimal("0")
TWO = Decimal("0.01")


def add_months(first_of_month, n):
    """date(2026, 12, 1), -1 -> date(2026, 11, 1)."""
    month = first_of_month.month - 1 + n
    return date(first_of_month.year + month // 12, month % 12 + 1, 1)


def daily_kwh_this_month(user_id, today):
    """kWh for each day from the 1st of this month up to today (gaps = 0)."""
    start = today.replace(day=1)
    rows = query("""SELECT DATE(timestamp) AS d, SUM(kwh) AS kwh FROM readings
                    WHERE user_id = %s AND timestamp >= %s AND timestamp < %s
                    GROUP BY DATE(timestamp)""",
                 (user_id, start, today + timedelta(days=1)))
    totals = {r["d"]: Decimal(r["kwh"]) for r in rows}
    return [{"day": d, "kwh": totals.get(start + timedelta(days=d - 1), ZERO).quantize(TWO)}
            for d in range(1, today.day + 1)]


def monthly_bills(user_id, today, months=12, skip_empty_start=True):
    """One row per month for the last `months` months (this month included),
    oldest first. Bills use the current slab tariff.

    skip_empty_start: leave out the months before the user's first reading.
    This month's row also gets projected kWh and bill (daily average so far,
    stretched over the whole month).
    """
    first = today.replace(day=1)
    start = add_months(first, -(months - 1))
    rows = query("""SELECT YEAR(timestamp) AS y, MONTH(timestamp) AS m, SUM(kwh) AS kwh
                    FROM readings
                    WHERE user_id = %s AND timestamp >= %s AND timestamp < %s
                    GROUP BY YEAR(timestamp), MONTH(timestamp)""",
                 (user_id, start, add_months(first, 1)))
    totals = {(int(r["y"]), int(r["m"])): Decimal(r["kwh"]) for r in rows}

    slabs = usage.load_slabs()
    out = []
    for i in range(months):
        month = add_months(start, i)
        kwh = totals.get((month.year, month.month), ZERO)
        if skip_empty_start and not out and kwh == 0:
            continue
        bill, _ = usage.compute_bill(kwh, slabs)
        row = {"month": month, "kwh": kwh.quantize(TWO), "bill": bill,
               "current": month == first,
               "projected_kwh": None, "projected_bill": None}
        if row["current"]:
            _, _, days_in_month = usage.month_bounds(today)
            projected = kwh / today.day * days_in_month
            row["projected_kwh"] = projected.quantize(TWO)
            row["projected_bill"], _ = usage.compute_bill(projected, slabs)
        out.append(row)
    return out

