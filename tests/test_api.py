"""Tests for the JSON readings API used by the 3D simulator."""
import re
from datetime import datetime, timedelta

import pytest

from app.api import validate_api_reading
from conftest import csrf, login, new_email, register

NOW = datetime(2026, 11, 28, 21, 0, 0)


# ---------- Validation (no database) ----------

def test_valid_reading_defaults():
    clean, errors = validate_api_reading({"kwh": 0.125, "appliance": "AC"}, NOW)
    assert errors == []
    assert str(clean["kwh"]) == "0.125"
    assert clean["source"] == "3d"
    assert clean["timestamp"] == NOW


@pytest.mark.parametrize("item, message", [
    ({"kwh": -1}, "greater than 0"),
    ({"kwh": "abc"}, "must be a number"),
    ({}, "must be a number"),
    ({"kwh": 0.0001}, "too small"),
    ({"kwh": 500}, "at most"),
    ({"kwh": 1, "source": "manual"}, "source"),
    ({"kwh": 1, "appliance": 42}, "appliance must be a string"),
    ({"kwh": 1, "appliance": "x" * 101}, "100 characters"),
    ({"kwh": 1, "timestamp": "yesterday"}, "ISO format"),
    ({"kwh": 1, "timestamp": (NOW + timedelta(hours=1)).isoformat()}, "future"),
    ({"kwh": 1, "timestamp": "2026-11-28T20:00:00+05:30"}, "timezone"),
    ("not an object", "JSON object"),
])
def test_invalid_readings(item, message):
    _, errors = validate_api_reading(item, NOW)
    assert any(message in e for e in errors), errors


# ---------- Endpoint (database) ----------

@pytest.fixture
def api_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    db_client.token = csrf(db_client, "/dashboard")
    return db_client


def post(client, body, token=None, **kwargs):
    headers = {} if token is None else {"X-CSRF-Token": token}
    return client.post("/api/readings", json=body, headers=headers, **kwargs)


def test_requires_login(db_client):
    resp = post(db_client, {"kwh": 1})
    assert resp.status_code == 401
    assert resp.get_json()["error"] == "Login required."


def test_requires_csrf_header(api_client):
    assert post(api_client, {"kwh": 1}).status_code == 400
    assert post(api_client, {"kwh": 1}, token="wrong").status_code == 400


def test_form_token_field_is_not_enough(api_client):
    resp = api_client.post("/api/readings", data={"csrf_token": api_client.token, "kwh": "1"})
    assert resp.status_code == 400


def test_requires_json(api_client):
    resp = api_client.post("/api/readings", data="kwh=1",
                           headers={"X-CSRF-Token": api_client.token,
                                    "Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status_code == 415


def test_single_reading_saved_with_3d_source(api_client):
    resp = post(api_client, {"kwh": 0.5, "appliance": "Air conditioner", "room": "Bedroom"},
                token=api_client.token)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["saved"] == 1 and body["today_kwh"] >= 0.5

    page = api_client.get("/readings/").get_data(as_text=True)
    assert "Air conditioner" in page and "0.500" in page and ">3d<" in page
    assert "Bedroom" in api_client.get("/appliances/").get_data(as_text=True)


def test_batch_saved(api_client):
    readings = [{"kwh": 0.01, "appliance": "TV"}, {"kwh": 0.02, "appliance": "Fan"},
                {"kwh": 0.03, "appliance": "TV"}]
    resp = post(api_client, {"readings": readings}, token=api_client.token)
    assert resp.status_code == 201
    assert resp.get_json()["saved"] == 3
    assert abs(resp.get_json()["total_kwh"] - 0.06) < 1e-9


def test_invalid_batch_saves_nothing(api_client):
    readings = [{"kwh": 0.5, "appliance": "TV"}, {"kwh": -2}]
    resp = post(api_client, {"readings": readings}, token=api_client.token)
    assert resp.status_code == 422
    assert any("readings[1]" in d for d in resp.get_json()["details"])
    assert "No readings yet" in api_client.get("/readings/").get_data(as_text=True)


def test_batch_size_limit(api_client):
    resp = post(api_client, {"readings": [{"kwh": 0.001}] * 51}, token=api_client.token)
    assert resp.status_code == 422


def test_crossing_limit_returns_alert(api_client):
    api_client.post("/appliances/limits", data={
        "csrf_token": api_client.token, "daily_kwh": "1", "monthly_kwh": ""})
    first = post(api_client, {"kwh": 0.8}, token=api_client.token).get_json()
    assert first["alerts"] == []
    second = post(api_client, {"kwh": 0.5}, token=api_client.token).get_json()
    assert len(second["alerts"]) == 1 and "Daily limit crossed" in second["alerts"][0]


def test_summary(api_client):
    post(api_client, {"kwh": 1.25}, token=api_client.token)
    body = api_client.get("/api/summary").get_json()
    assert body["today_kwh"] == 1.25 and body["month_kwh"] >= 1.25
    assert body["slabs"] and body["slabs"][0]["from_unit"] == 0


def test_simulator_page(api_client):
    page = api_client.get("/simulator/").get_data(as_text=True)
    assert re.search(r'<meta name="csrf-token" content="[^"]+">', page)
    assert "simulator/main.js" in page and "importmap" in page
    assert all(f'data-scene="{s}"' in page for s in ("house", "office", "factory"))
