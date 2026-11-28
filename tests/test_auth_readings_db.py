"""End-to-end tests against the real MySQL database."""
from conftest import csrf, login, logout, new_email, register


def test_health_ok(db_client):
    resp = db_client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["database"] == "connected"


def test_register_login_logout(db_client):
    email = new_email()
    resp = register(db_client, email)
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]

    resp = login(db_client, email)
    assert resp.status_code == 302 and "/dashboard" in resp.headers["Location"]
    assert b"Test User" in db_client.get("/readings/").data

    logout(db_client)
    assert db_client.get("/readings/").status_code == 302


def test_duplicate_email_rejected(db_client):
    email = new_email()
    register(db_client, email)
    resp = register(db_client, email)
    assert resp.status_code == 400
    assert b"already exists" in resp.data


def test_wrong_password_rejected(db_client):
    email = new_email()
    register(db_client, email)
    resp = login(db_client, email, password="wrong-password")
    assert resp.status_code == 401
    assert db_client.get("/readings/").status_code == 302


def test_add_and_list_reading(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)

    resp = db_client.post("/readings/new", data={
        "csrf_token": csrf(db_client, "/readings/new"),
        "date": "2026-11-01", "time": "07:45", "kwh": "3.25", "appliance": "Geyser",
    })
    assert resp.status_code == 302

    page = db_client.get("/readings/").get_data(as_text=True)
    assert "Geyser" in page
    assert "3.250" in page
    assert "01 Nov 2026" in page


def test_invalid_reading_not_saved(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    resp = db_client.post("/readings/new", data={
        "csrf_token": csrf(db_client, "/readings/new"), "date": "2026-11-01", "kwh": "-1",
    })
    assert resp.status_code == 400
    assert "No readings yet" in db_client.get("/readings/").get_data(as_text=True)


def test_users_only_see_their_own_readings(db_client, db_app):
    alice, bob = new_email(), new_email()
    register(db_client, alice, name="Alice")
    register(db_client, bob, name="Bob")

    login(db_client, alice)
    db_client.post("/readings/new", data={
        "csrf_token": csrf(db_client, "/readings/new"),
        "date": "2026-11-02", "kwh": "9.999", "appliance": "Alice heater",
    })
    logout(db_client)

    other = db_app.test_client()
    login(other, bob)
    page = other.get("/readings/").get_data(as_text=True)
    assert "Alice heater" not in page
    assert "No readings yet" in page
