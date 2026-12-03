"""Bill history page and the month-by-month numbers behind it."""
import re
from datetime import date
from decimal import Decimal

import pytest

from app.charts import add_months
from conftest import login, new_email, register
from test_step5_db import add_reading, today


def test_add_months():
    assert add_months(date(2026, 12, 1), -1) == date(2026, 11, 1)
    assert add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert add_months(date(2026, 12, 1), 1) == date(2027, 1, 1)
    assert add_months(date(2026, 3, 1), -14) == date(2025, 1, 1)


@pytest.fixture
def user_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    return db_client


def bill_for(db_app, kwh):
    from app import usage
    with db_app.app_context():
        bill, _ = usage.compute_bill(Decimal(kwh), usage.load_slabs())
    return f"{bill:,.2f}"


def test_bills_requires_login(db_client):
    assert db_client.get("/bills").status_code == 302


def test_bills_empty_state(user_client):
    html = user_client.get("/bills").get_data(as_text=True)
    assert "No readings yet" in html
    assert 'href="/bills"' in html          # sidebar link


def test_bills_newest_first_with_slab_bill_and_projection(user_client, db_app):
    day = today(db_app)
    first = day.replace(day=1)
    two_ago = add_months(first, -2)
    one_ago = add_months(first, -1)
    add_reading(user_client, two_ago.replace(day=5), "150")
    add_reading(user_client, one_ago.replace(day=10), "40")
    add_reading(user_client, one_ago.replace(day=11), "40")
    add_reading(user_client, day, "10")

    html = user_client.get("/bills").get_data(as_text=True)
    table = html[html.index('id="bill-history"'):]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)[1:]   # skip header
    months = [re.sub(r"<[^>]+>", " ", r).split()[0:2] for r in rows]

    # Newest first: this month (so far), this month (projected), then older months.
    this_month = first.strftime("%B")
    assert months[0][0] == this_month and "so far" in rows[0]
    assert months[1][0] == this_month and "projected" in rows[1]
    assert months[2][0] == one_ago.strftime("%B")
    assert months[3][0] == two_ago.strftime("%B")

    # Each past month shows its kWh and the slab bill for that kWh.
    assert "80.00" in rows[2] and bill_for(db_app, "80") in rows[2]
    assert "150.00" in rows[3] and bill_for(db_app, "150") in rows[3]

    # Projected = 10 kWh so far, stretched over the whole month.
    from app import usage
    _, _, days_in_month = usage.month_bounds(day)
    projected = Decimal(10) / day.day * days_in_month
    assert f"{projected.quantize(Decimal('0.01')):.2f}" in rows[1]
    assert bill_for(db_app, projected) in rows[1]


def test_bills_skip_months_before_first_reading(user_client, db_app):
    day = today(db_app)
    add_reading(user_client, day, "5")
    html = user_client.get("/bills").get_data(as_text=True)
    older = add_months(day.replace(day=1), -1).strftime("%B %Y")
    assert older not in html
    assert "Total, past months" not in html


def test_bills_show_only_own_readings(db_client, db_app):
    day = today(db_app)
    other = new_email()
    register(db_client, other)
    login(db_client, other)
    add_reading(db_client, day, "77.7")
    db_client.post("/logout", data={"csrf_token": re.search(
        r'name="csrf_token" value="([^"]+)"',
        db_client.get("/readings/").get_data(as_text=True)).group(1)})

    me = new_email()
    register(db_client, me)
    login(db_client, me)
    html = db_client.get("/bills").get_data(as_text=True)
    assert "77.70" not in html
    assert "No readings yet" in html
