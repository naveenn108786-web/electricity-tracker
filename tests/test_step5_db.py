"""Dashboard, appliances, limits, alerts and tariff against real MySQL."""
from datetime import timedelta

import pymysql
import pytest

from conftest import _connect, csrf, login, new_email, register


@pytest.fixture
def user_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    db_client.email = email
    return db_client


@pytest.fixture
def restore_tariff(db_config):
    """Tariff is shared by everyone: put the original rows back after a test."""
    conn = _connect(db_config)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("SELECT from_unit, to_unit, rate FROM tariff_slabs ORDER BY from_unit")
        saved = cur.fetchall()
    yield
    with conn.cursor() as cur:
        cur.execute("DELETE FROM tariff_slabs")
        for s in saved:
            cur.execute("INSERT INTO tariff_slabs (from_unit, to_unit, rate) VALUES (%s, %s, %s)",
                        (s["from_unit"], s["to_unit"], s["rate"]))
    conn.close()


def today(app):
    from app.timeutil import local_today
    with app.app_context():
        return local_today()


def add_reading(client, day, kwh, appliance=""):
    return client.post("/readings/new", data={
        "csrf_token": csrf(client, "/readings/new"),
        "date": day.isoformat(), "kwh": str(kwh), "appliance": appliance,
    }, follow_redirects=True)


def set_limits(client, daily="", monthly=""):
    return client.post("/appliances/limits", data={
        "csrf_token": csrf(client, "/appliances/"),
        "daily_kwh": daily, "monthly_kwh": monthly,
    }, follow_redirects=True)


def test_dashboard_requires_login(db_client):
    assert db_client.get("/dashboard").status_code == 302


def test_dashboard_stats(user_client, db_app):
    day = today(db_app)
    add_reading(user_client, day, "2.5", "Geyser")
    add_reading(user_client, day, "1.5", "TV")
    page = user_client.get("/dashboard").get_data(as_text=True)
    assert "4.00" in page          # today's kWh
    assert "Geyser" in page        # top appliance
    assert "Bill breakdown" in page and "₹" in page


def test_crossing_daily_limit_raises_one_alert(user_client, db_app):
    day = today(db_app)
    set_limits(user_client, daily="5")
    add_reading(user_client, day, "4")
    assert "Daily limit crossed" not in user_client.get("/dashboard").get_data(as_text=True)

    resp = add_reading(user_client, day, "2")
    assert "Daily limit crossed" in resp.get_data(as_text=True)   # flashed right away
    add_reading(user_client, day, "1")                             # still over: no duplicate
    page = user_client.get("/dashboard").get_data(as_text=True)
    assert page.count("Daily limit crossed") == 1


def test_monthly_limit_alert_and_dismiss(user_client, db_app):
    day = today(db_app)
    set_limits(user_client, monthly="10")
    add_reading(user_client, day, "12")
    page = user_client.get("/dashboard").get_data(as_text=True)
    assert "Monthly limit crossed" in page

    user_client.post("/alerts/dismiss-all", data={"csrf_token": csrf(user_client, "/dashboard")})
    assert "Monthly limit crossed" not in user_client.get("/dashboard").get_data(as_text=True)


def test_setting_limit_below_current_usage_alerts(user_client, db_app):
    add_reading(user_client, today(db_app), "8")
    resp = set_limits(user_client, daily="5")
    assert "Daily limit crossed" in resp.get_data(as_text=True)


def test_past_reading_does_not_count_today(user_client, db_app):
    set_limits(user_client, daily="5")
    add_reading(user_client, today(db_app) - timedelta(days=40), "3")
    page = user_client.get("/dashboard").get_data(as_text=True)
    assert "Daily limit crossed" not in page


def test_appliance_add_edit_delete(user_client):
    token = csrf(user_client, "/appliances/")
    user_client.post("/appliances/", data={"csrf_token": token, "name": "Heater", "room": "Hall"})
    page = user_client.get("/appliances/").get_data(as_text=True)
    assert "Heater" in page and "Hall" in page

    resp = user_client.post("/appliances/", data={"csrf_token": token, "name": "Heater"},
                            follow_redirects=True)
    assert "already have an appliance" in resp.get_data(as_text=True)

    import re
    appliance_id = re.search(r"/appliances/(\d+)/edit", page).group(1)
    user_client.post(f"/appliances/{appliance_id}/edit",
                     data={"csrf_token": token, "name": "Room heater", "room": "Bedroom"})
    page = user_client.get("/appliances/").get_data(as_text=True)
    assert "Room heater" in page and "Bedroom" in page

    resp = user_client.post(f"/appliances/{appliance_id}/delete", data={"csrf_token": token},
                            follow_redirects=True)
    assert "Deleted Room heater" in resp.get_data(as_text=True)     # flash message
    assert "Room heater" not in user_client.get("/appliances/").get_data(as_text=True)


def test_cannot_touch_another_users_appliance(db_client, db_app):
    import re
    alice, bob = new_email(), new_email()
    register(db_client, alice)
    register(db_client, bob)
    login(db_client, alice)
    db_client.post("/appliances/", data={"csrf_token": csrf(db_client, "/appliances/"),
                                         "name": "Alice AC"})
    page = db_client.get("/appliances/").get_data(as_text=True)
    appliance_id = re.search(r"/appliances/(\d+)/edit", page).group(1)

    other = db_app.test_client()
    login(other, bob)
    token = csrf(other, "/appliances/")
    assert other.get(f"/appliances/{appliance_id}/edit").status_code == 404
    assert other.post(f"/appliances/{appliance_id}/delete",
                      data={"csrf_token": token}).status_code == 404


def test_tariff_edit_needs_admin(user_client, db_config, restore_tariff):
    data = {"csrf_token": csrf(user_client, "/tariff/"),
            "from_unit": ["0"], "to_unit": [""], "rate": ["5"]}
    assert user_client.post("/tariff/", data=data).status_code == 403

    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET role = 'admin' WHERE email = %s", (user_client.email,))
    conn.close()

    resp = user_client.post("/tariff/", data=data, follow_redirects=True)
    assert "Tariff saved" in resp.get_data(as_text=True)

    bad = {**data, "from_unit": ["5"]}
    assert user_client.post("/tariff/", data=bad).status_code == 400
