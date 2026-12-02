"""User dashboard: stat cards, charts, bill estimate and alerts."""
from decimal import Decimal

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import charts
from . import tips as tips_mod
from . import usage
from .auth import login_required
from .timeutil import local_today

bp = Blueprint("dashboard", __name__)


@bp.route("/dashboard")
@login_required
def index():
    uid = g.user["id"]
    today = local_today()
    limits = usage.get_limits(uid)
    today_kwh = usage.day_kwh(uid, today)
    month_kwh = usage.month_kwh(uid, today)
    slabs = usage.load_slabs()
    bill, breakdown = usage.compute_bill(month_kwh, slabs)

    # Projection: this month's daily average so far, stretched over the month.
    _, _, days_in_month = usage.month_bounds(today)
    projected_kwh = month_kwh / today.day * days_in_month
    projected_bill, _ = usage.compute_bill(projected_kwh, slabs)

    return render_template(
        "dashboard.html",
        today=today,
        today_kwh=today_kwh,
        month_kwh=month_kwh,
        limits=limits,
        today_level=usage.level(today_kwh, limits["daily_kwh"]),
        month_level=usage.level(month_kwh, limits["monthly_kwh"]),
        bill=bill,
        breakdown=breakdown,
        projected_bill=projected_bill,
        projected_kwh=projected_kwh.quantize(Decimal("0.01")),
        top=usage.top_appliance(uid, today),
        alerts=usage.unseen_alerts(uid),
        tips=tips_mod.build_tips(tips_mod.gather_stats(uid, today)),
        chart_data=chart_data(uid, today, limits["daily_kwh"]),
    )


def chart_data(user_id, today, daily_limit=None):
    """JSON-ready data for the two dashboard charts."""
    daily = charts.daily_kwh_this_month(user_id, today)
    months = charts.monthly_bills(user_id, today, months=6, skip_empty_start=False)
    return {
        "daily": {"labels": [d["day"] for d in daily],
                  "kwh": [float(d["kwh"]) for d in daily],
                  "limit": float(daily_limit) if daily_limit else None},
        "monthly": {
            "labels": [m["month"].strftime("%b %Y") + (" (projected)" if m["current"] else "")
                       for m in months],
            # This month is shown as its projected bill, so it compares
            # fairly with the full months before it.
            "cost": [float(m["projected_bill"] if m["current"] else m["bill"])
                     for m in months],
        },
    }


@bp.route("/alerts/<int:alert_id>/dismiss", methods=["POST"])
@login_required
def dismiss_alert(alert_id):
    usage.mark_seen(g.user["id"], alert_id)
    return redirect(_back())


@bp.route("/alerts/dismiss-all", methods=["POST"])
@login_required
def dismiss_all():
    usage.mark_seen(g.user["id"])
    flash("All alerts marked as seen.", "success")
    return redirect(_back())


def _back():
    """Return to the Alerts page when the button was pressed there."""
    if request.form.get("back") == "alerts":
        return url_for("alerts.index")
    return url_for("dashboard.index")
