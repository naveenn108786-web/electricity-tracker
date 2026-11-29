"""User dashboard: stat cards, bill estimate and alerts."""
from decimal import Decimal

from flask import Blueprint, flash, g, redirect, render_template, url_for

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
    )


@bp.route("/alerts/<int:alert_id>/dismiss", methods=["POST"])
@login_required
def dismiss_alert(alert_id):
    usage.mark_seen(g.user["id"], alert_id)
    return redirect(url_for("dashboard.index"))


@bp.route("/alerts/dismiss-all", methods=["POST"])
@login_required
def dismiss_all():
    usage.mark_seen(g.user["id"])
    flash("All alerts marked as seen.", "success")
    return redirect(url_for("dashboard.index"))
