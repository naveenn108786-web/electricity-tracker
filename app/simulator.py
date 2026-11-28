"""3D live simulator page (the scene itself lives in static/simulator/)."""
from flask import Blueprint, render_template

from .auth import login_required

bp = Blueprint("simulator", __name__, url_prefix="/simulator")


@bp.route("/")
@login_required
def index():
    return render_template("simulator.html")
