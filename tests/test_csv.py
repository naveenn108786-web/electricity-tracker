"""CSV export and import of readings."""
import csv
import io
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.csvio import MAX_BYTES, parse_csv, to_csv
from conftest import csrf, login, new_email, register

TODAY = date(2026, 11, 29)


# ---------- Pure functions ----------

def test_to_csv_columns_and_formula_guard():
    text = to_csv([{"timestamp": datetime(2026, 11, 2, 7, 5), "appliance": "=HYPERLINK(1)",
                    "kwh": Decimal("1.5"), "source": "manual"},
                   {"timestamp": datetime(2026, 11, 3, 0, 0), "appliance": None,
                    "kwh": Decimal("0.25"), "source": "3d"}])
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["date", "time", "appliance", "kWh", "source"]
    assert rows[1] == ["2026-11-02", "07:05", "'=HYPERLINK(1)", "1.500", "manual"]
    assert rows[2] == ["2026-11-03", "00:00", "", "0.250", "3d"]


def test_parse_valid_file_round_trips_export():
    exported = to_csv([{"timestamp": datetime(2026, 11, 2, 7, 5), "appliance": "=x",
                        "kwh": Decimal("1.5"), "source": "manual"}])
    assert "'=x" in exported
    readings, errors = parse_csv(("﻿" + exported).encode(), TODAY)
    assert errors == []
    assert readings == [{"timestamp": datetime(2026, 11, 2, 7, 5), "kwh": Decimal("1.500"),
                         "appliance": "=x"}]


def test_parse_accepts_excel_dates_optional_columns_and_blank_lines():
    data = "Date,kWh,Appliance\n29/11/2026,2,Fan\n\n28-11-2026,0.5,\n".encode()
    readings, errors = parse_csv(data, TODAY)
    assert errors == []
    assert [r["timestamp"] for r in readings] == [datetime(2026, 11, 29), datetime(2026, 11, 28)]
    assert readings[1]["appliance"] is None


@pytest.mark.parametrize("line, message", [
    ("2026-13-01,10:00,Fan,1", "date '2026-13-01' is not a real date"),
    ("2026-11-31,10:00,Fan,1", "date '2026-11-31' is not a real date"),
    ("2026-02-29,10:00,Fan,1", "date '2026-02-29' is not a real date"),
    ("31/11/2026,10:00,Fan,1", "date '31/11/2026' is not a real date"),
    ("Nov 3 2026,10:00,Fan,1", "date 'Nov 3 2026' is not YYYY-MM-DD"),
    ("2026/11/03,10:00,Fan,1", "date '2026/11/03' is not YYYY-MM-DD"),
    ("2026-11-01,25:00,Fan,1", "time '25:00'"),
    ("2026-11-01,10:00,Fan,0", "greater than 0"),
    ("2026-11-01,10:00,Fan,-1", "greater than 0"),
    ("2026-11-01,10:00,Fan,abc", "not a number"),
    ("2026-11-01,10:00,Fan,999999", "too large"),
    ("2026-11-01,10:00,Fan,0.0001", "too small"),
    ("2026-11-01,10:00,Fan,NaN", "greater than 0"),
    ("2026-12-25,10:00,Fan,1", "future"),
    pytest.param("2026-11-01,10:00," + "x" * 101 + ",1", "longer than 100",
                 id="appliance-name-too-long"),
])
def test_parse_reports_bad_rows_with_line_numbers(line, message):
    data = f"date,time,appliance,kWh\n2026-11-01,09:00,TV,1\n{line}\n".encode()
    readings, errors = parse_csv(data, TODAY)
    assert len(errors) == 1 and errors[0].startswith("Line 3:"), errors
    assert message in errors[0]


# Explicit ids: without them pytest uses the data itself as the test name,
# and a 1 MB name printed by `pytest -v` stalled GitHub Actions for ~30 min.
@pytest.mark.parametrize("data, message", [
    pytest.param(b"", "empty", id="empty"),
    pytest.param(b"time,appliance\n10:00,Fan\n", "Missing: date, kwh", id="missing-columns"),
    pytest.param(b"date,kWh\n", "no readings", id="header-only"),
    pytest.param("date,kWh\n2026-11-01,1\n".encode("utf-16"), "UTF-8", id="utf-16"),
    pytest.param(b"x" * (MAX_BYTES + 1), "larger than 1 MB", id="larger-than-1MB"),
])
def test_parse_whole_file_problems(data, message):
    readings, errors = parse_csv(data, TODAY)
    assert any(message in e for e in errors), errors


# ---------- Endpoints (database) ----------

@pytest.fixture
def user(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    return db_client


def upload(client, text, name="readings.csv"):
    data = text.encode() if isinstance(text, str) else text
    return client.post("/readings/import", data={
        "csrf_token": csrf(client, "/readings/"),
        "file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def readings_csv(client, **params):
    resp = client.get("/readings/export.csv", query_string=params)
    assert resp.status_code == 200 and resp.mimetype == "text/csv"
    assert "attachment" in resp.headers["Content-Disposition"]
    return list(csv.reader(io.StringIO(resp.get_data(as_text=True))))


def test_export_requires_login(db_client):
    assert db_client.get("/readings/export.csv").status_code == 302


def test_import_then_export_with_filters(user):
    resp = upload(user, "date,time,appliance,kWh,source\n"
                        "2026-11-01,08:00,Geyser,2.5,manual\n"
                        "2026-11-02,19:30,AC,1.25,3d\n"
                        "2026-11-03,,AC,0.5,\n")
    assert resp.status_code == 302
    page = user.get(resp.headers["Location"]).get_data(as_text=True)
    assert "Imported 3 readings" in page

    rows = readings_csv(user)
    assert rows[0] == ["date", "time", "appliance", "kWh", "source"]
    assert sorted(rows[1:]) == [["2026-11-01", "08:00", "Geyser", "2.500", "import"],
                                ["2026-11-02", "19:30", "AC", "1.250", "import"],
                                ["2026-11-03", "00:00", "AC", "0.500", "import"]]
    # The same filters as the page: source and a date range.
    assert len(readings_csv(user, source="import")) == 4
    assert len(readings_csv(user, source="manual")) == 1
    assert [r[0] for r in readings_csv(user, **{"from": "2026-11-02", "to": "2026-11-02"})[1:]] == ["2026-11-02"]
    # Appliances were created once each.
    assert user.get("/appliances/").get_data(as_text=True).count(">AC<") == 1


def test_export_only_contains_own_readings(user, db_app):
    upload(user, "date,kWh,appliance\n2026-11-05,7.777,Secret pump\n")
    other = db_app.test_client()
    email = new_email()
    register(other, email)
    login(other, email)
    body = other.get("/readings/export.csv").get_data(as_text=True)
    assert "Secret pump" not in body and "7.777" not in body
    assert body.strip() == "date,time,appliance,kWh,source"


def test_import_is_all_or_nothing(user):
    resp = upload(user, "date,time,appliance,kWh\n"
                        "2026-11-01,08:00,Fan,1\n"
                        "2026-11-02,08:00,Fan,-3\n"
                        "bad-date,08:00,Fan,1\n")
    assert resp.status_code == 400
    body = resp.get_data(as_text=True)
    assert "Nothing was imported: 2 problems" in body
    assert "Line 3:" in body and "Line 4:" in body
    assert len(readings_csv(user)) == 1          # header only: nothing saved
    assert ">Fan<" not in user.get("/appliances/").get_data(as_text=True)


def test_import_file_size_limit(user):
    big = "date,kWh\n" + "2026-11-01,1\n" * 90000    # ~1.1 MB
    assert len(big) > MAX_BYTES
    resp = upload(user, big)
    assert resp.status_code == 400
    assert "larger than 1 MB" in resp.get_data(as_text=True)
    assert len(readings_csv(user)) == 1


def test_import_way_too_large_is_rejected_cleanly(user):
    resp = upload(user, b"x" * (3 * 1024 * 1024))
    assert resp.status_code == 302
    assert "larger than 1 MB" in user.get(resp.headers["Location"]).get_data(as_text=True)


def test_import_needs_a_file_and_csrf(user):
    resp = user.post("/readings/import", data={"csrf_token": csrf(user, "/readings/")},
                     content_type="multipart/form-data")
    assert resp.status_code == 302
    resp = user.post("/readings/import", data={"file": (io.BytesIO(b"date,kWh\n"), "a.csv")},
                     content_type="multipart/form-data")
    assert resp.status_code == 400


def test_import_counted_in_metrics(user):
    def imported(body):
        for line in body.splitlines():
            if line.startswith('electricity_readings_posted_total{source="import"}'):
                return float(line.split()[-1])
        return 0.0
    before = imported(user.get("/metrics").get_data(as_text=True))
    upload(user, "date,kWh\n2026-11-01,1\n2026-11-02,1\n")
    assert imported(user.get("/metrics").get_data(as_text=True)) == before + 2
