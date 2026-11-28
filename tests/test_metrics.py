"""Tests for the Prometheus /metrics endpoint."""
from prometheus_client.parser import text_string_to_metric_families

from app.timeutil import local_today
from conftest import csrf, login, new_email, register

EXPECTED = [
    "http_requests_total",
    "http_request_duration_seconds_bucket",
    "electricity_readings_posted_total",
    "electricity_alerts_fired_total",
    "electricity_logins_total",
    "electricity_registrations_total",
    "electricity_db_up",
]


def scrape(client):
    resp = client.get("/metrics")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def value(body, name, **labels):
    """Sum of every sample called `name` whose labels include `labels`."""
    total = 0.0
    for family in text_string_to_metric_families(body):
        for s in family.samples:
            if s.name == name and all(s.labels.get(k) == v for k, v in labels.items()):
                total += s.value
    return total


# ---------- No database ----------

def test_metrics_ok_without_login(client):
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert resp.mimetype == "text/plain"


def test_expected_metric_names(client):
    client.get("/login")  # make sure at least one request was counted
    body = scrape(client)
    names = {s.name for f in text_string_to_metric_families(body) for s in f.samples}
    for name in EXPECTED:
        assert name in names, f"{name} missing"
    assert "# TYPE http_request_duration_seconds histogram" in body


def test_db_down_reported_as_zero(client):
    # The `client` fixture points at a closed port, so the DB is "down".
    assert value(scrape(client), "electricity_db_up") == 0


def test_requests_labelled_by_rule_not_path(client):
    client.get("/appliances/12345/edit")   # login redirect, real id in the URL
    client.get("/no-such-page?email=a@b.c")
    body = scrape(client)
    assert value(body, "http_requests_total", endpoint="/appliances/<int:appliance_id>/edit") >= 1
    assert value(body, "http_requests_total", endpoint="unmatched", status="404") >= 1
    assert "12345" not in body and "a@b.c" not in body and "no-such-page" not in body


# ---------- With the database ----------

def test_db_up_and_counters(db_client):
    before = scrape(db_client)
    email = new_email()
    register(db_client, email)
    assert login(db_client, email, password="wrong-password").status_code == 401
    assert login(db_client, email).status_code == 302
    with db_client.application.app_context():
        today = local_today()
    resp = db_client.post("/readings/new", data={
        "csrf_token": csrf(db_client, "/readings/new"), "kwh": "1.5",
        "appliance": "Kettle", "date": today.isoformat(), "time": "10:00"})
    assert resp.status_code == 302
    after = scrape(db_client)

    assert value(after, "electricity_db_up") == 1
    for name, labels in [("electricity_registrations_total", {}),
                         ("electricity_logins_total", {"result": "success"}),
                         ("electricity_logins_total", {"result": "failure"}),
                         ("electricity_readings_posted_total", {"source": "manual"})]:
        assert value(after, name, **labels) == value(before, name, **labels) + 1, name
    assert value(after, "electricity_recorded_kwh", source="manual") >= 1.5


def test_no_sensitive_data(db_app, db_client):
    email = new_email()
    password = "S3cret-pass-xyz"
    register(db_client, email, password=password, name="Secret Name Person")
    login(db_client, email, password=password)
    body = scrape(db_client).lower()
    for secret in (email, password, "secret name person",
                   db_app.config["SECRET_KEY"], db_app.config["DB_PASSWORD"],
                   db_app.config["DB_USER"], "@", "pytest.local"):
        assert secret and secret.lower() not in body, f"leaked: {secret!r}"
