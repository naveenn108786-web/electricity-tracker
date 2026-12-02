"""Dashboard charts: daily kWh this month and monthly cost for 6 months."""
import json
import re
from decimal import Decimal

import pytest

from app.charts import add_months
from conftest import login, new_email, register
from test_step5_db import add_reading, set_limits, today


def test_chart_library_is_bundled_locally(client):
    res = client.get("/static/vendor/chartjs/chart.umd.js")
    assert res.status_code == 200
    assert b"Chart.js v4" in res.data[:200]
    assert client.get("/static/dashboard-charts.js").status_code == 200


@pytest.fixture
def user_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    return db_client


def chart_json(html):
    match = re.search(r'<script type="application/json" id="chart-data">(.*?)</script>',
                      html, re.S)
    assert match, "no chart data on the dashboard"
    return json.loads(match.group(1))


def test_dashboard_loads_charts_without_cdn(user_client):
    html = user_client.get("/dashboard").get_data(as_text=True)
    assert 'src="/static/vendor/chartjs/chart.umd.js"' in html
    assert 'id="chart-daily"' in html and 'id="chart-monthly"' in html
    assert "cdn" not in html.lower()


def test_daily_chart_covers_this_month_up_to_today(user_client, db_app):
    day = today(db_app)
    add_reading(user_client, day, "2.5")
    add_reading(user_client, day, "1.5")
    add_reading(user_client, add_months(day.replace(day=1), -1), "9")  # last month: not shown
    set_limits(user_client, daily="3")

    data = chart_json(user_client.get("/dashboard").get_data(as_text=True))
    daily = data["daily"]
    assert daily["labels"] == list(range(1, day.day + 1))
    assert daily["kwh"][-1] == 4.0
    assert sum(daily["kwh"]) == 4.0
    assert daily["limit"] == 3.0


def test_monthly_cost_line_has_six_months_with_projection(user_client, db_app):
    from app import usage
    day = today(db_app)
    first = day.replace(day=1)
    add_reading(user_client, add_months(first, -2).replace(day=3), "120")
    add_reading(user_client, day, "6")

    data = chart_json(user_client.get("/dashboard").get_data(as_text=True))
    monthly = data["monthly"]
    assert len(monthly["labels"]) == len(monthly["cost"]) == 6
    assert monthly["labels"][-1] == first.strftime("%b %Y") + " (projected)"
    assert monthly["labels"][-3] == add_months(first, -2).strftime("%b %Y")
    assert monthly["cost"][:3] == [0.0, 0.0, 0.0]        # months with no readings

    with db_app.app_context():
        slabs = usage.load_slabs()
        two_ago, _ = usage.compute_bill(Decimal("120"), slabs)
        _, _, days_in_month = usage.month_bounds(day)
        projected, _ = usage.compute_bill(Decimal(6) / day.day * days_in_month, slabs)
    assert monthly["cost"][-3] == float(two_ago)
    assert monthly["cost"][-1] == float(projected)


def test_chart_data_is_only_this_users(db_client, db_app):
    day = today(db_app)
    register(db_client, other := new_email())
    login(db_client, other)
    add_reading(db_client, day, "50")

    fresh = db_app.test_client()
    register(fresh, me := new_email())
    login(fresh, me)
    data = chart_json(fresh.get("/dashboard").get_data(as_text=True))
    assert sum(data["daily"]["kwh"]) == 0
    assert sum(data["monthly"]["cost"]) == 0
