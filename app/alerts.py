"""Alerts page: every limit alert of the user, newest first."""
from flask import Blueprint, g, render_template

from . import usage
from .auth import login_required

bp = Blueprint("alerts", __name__)


@bp.route("/alerts")
@login_required
def index():
    alerts = usage.all_alerts(g.user["id"])
    return render_template("alerts.html", alerts=alerts,
                           unseen=sum(1 for a in alerts if not a["seen"]))
