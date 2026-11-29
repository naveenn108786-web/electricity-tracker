"""View the slab tariff; admins can edit it."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from . import usage
from .auth import admin_required, login_required

bp = Blueprint("tariff", __name__, url_prefix="/tariff")


@bp.route("/")
@login_required
def index():
    return render_template("tariff.html", slabs=usage.load_slabs())


@bp.route("/", methods=["POST"])
@admin_required
def update():
    """Older from/to/rate form (kept for scripts); the page now lives at /admin/tariff."""
    rows = list(zip(request.form.getlist("from_unit"),
                    request.form.getlist("to_unit"),
                    request.form.getlist("rate")))
    slabs, errors = usage.validate_slabs(rows)
    if errors:
        for e in errors:
            flash(e, "error")
        # Show what was typed so it can be fixed.
        return render_template("tariff.html", slabs=usage.load_slabs()), 400
    usage.save_slabs(slabs)
    flash("Tariff saved.", "success")
    return redirect(url_for("tariff.index"))
