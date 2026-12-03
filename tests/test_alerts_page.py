"""Alerts page: the user's alerts, newest first, with kWh vs limit."""
import re

import pytest

from conftest import _connect, csrf, login, new_email, register
from test_step5_db import add_reading, set_limits, today


@pytest.fixture
def user_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    db_client.email = email
    return db_client


def table_rows(html):
    table = html[html.index('id="alerts-table"'):]
    return [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r)).strip()
            for r in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)[1:]]


def test_alerts_requires_login(db_client):
    assert db_client.get("/alerts").status_code == 302


def test_alerts_empty_state_and_sidebar_link(user_client):
    html = user_client.get("/alerts").get_data(as_text=True)
    assert "No alerts yet" in html
    assert 'href="/alerts"' in html


def test_alerts_listed_newest_first_with_kwh_vs_limit(user_client, db_app):
    day = today(db_app)
    set_limits(user_client, daily="5", monthly="1000")
    add_reading(user_client, day, "7.5")               # daily alert only
    set_limits(user_client, daily="5", monthly="6")    # monthly alert, created later

    rows = table_rows(user_client.get("/alerts").get_data(as_text=True))
    assert len(rows) == 2
    monthly, daily = rows                               # newest first
    assert "monthly" in monthly and day.strftime("%B %Y") in monthly
    assert "7.50 6.00 +1.50" in monthly
    assert "daily" in daily and day.strftime("%d %b %Y") in daily
    assert "7.50 5.00 +2.50" in daily
    assert monthly.count("Mark seen") == 1


def test_numbers_are_saved_in_their_own_columns(user_client, db_app, db_config):
    set_limits(user_client, daily="1")
    add_reading(user_client, today(db_app), "3.25")
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("""SELECT a.used_kwh, a.limit_kwh FROM alerts a
                       JOIN users u ON u.id = a.user_id WHERE u.email = %s""",
                    (user_client.email,))
        used, limit = cur.fetchone()
    conn.close()
    assert (float(used), float(limit)) == (3.25, 1.0)


def test_old_alerts_get_numbers_from_the_message(user_client, db_config):
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE email = %s", (user_client.email,))
        uid = cur.fetchone()[0]
        cur.execute("""INSERT INTO alerts (user_id, kind, period, message, created_at)
                       VALUES (%s, 'monthly', '2026-10', %s, '2026-10-20 10:00:00')""",
                    (uid, "Monthly limit crossed for October 2026: "
                          "212.40 kWh used (limit 200.00 kWh)."))
    conn.close()
    rows = table_rows(user_client.get("/alerts").get_data(as_text=True))
    assert rows == [rows[0]] and "October 2026" in rows[0]
    assert "212.40 200.00 +12.40" in rows[0]


def test_mark_seen_from_alerts_page_comes_back(user_client, db_app):
    set_limits(user_client, daily="1")
    add_reading(user_client, today(db_app), "2")
    html = user_client.get("/alerts").get_data(as_text=True)
    alert_id = re.search(r'/alerts/(\d+)/dismiss', html).group(1)
    res = user_client.post(f"/alerts/{alert_id}/dismiss",
                           data={"csrf_token": csrf(user_client, "/alerts"), "back": "alerts"})
    assert res.status_code == 302 and res.headers["Location"].endswith("/alerts")
    html = user_client.get("/alerts").get_data(as_text=True)
    assert "Seen" in table_rows(html)[0]
    assert "Mark all seen" not in html
    # Still listed (the page shows seen alerts too), but gone from the dashboard.
    assert "Daily limit crossed" not in user_client.get("/dashboard").get_data(as_text=True)


def test_alerts_are_private(db_client, db_app):
    register(db_client, a := new_email())
    login(db_client, a)
    set_limits(db_client, daily="1")
    add_reading(db_client, today(db_app), "4")

    other = db_app.test_client()
    register(other, b := new_email())
    login(other, b)
    assert "No alerts yet" in other.get("/alerts").get_data(as_text=True)
