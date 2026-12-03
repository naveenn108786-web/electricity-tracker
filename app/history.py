"""Bill history: each month's kWh and slab bill, newest first."""
from flask import Blueprint, g, render_template

from . import charts
from .auth import login_required
from .timeutil import local_today

bp = Blueprint("history", __name__)

MONTHS = 12


@bp.route("/bills")
@login_required
def index():
    today = local_today()
    months = charts.monthly_bills(g.user["id"], today, months=MONTHS)
    past = [m for m in months if not m["current"]]
    current = next((m for m in months if m["current"]), None)
    return render_template(
        "history.html",
        months=list(reversed(months)),   # newest first
        current=current,
        total_past=sum(m["bill"] for m in past) if past else None,
        months_shown=MONTHS,
    )
