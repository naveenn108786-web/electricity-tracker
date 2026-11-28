"""Unit tests for form validation (no database needed)."""
from datetime import date, datetime
from decimal import Decimal

from app.auth import validate_registration
from app.readings import validate_reading

TODAY = date(2026, 11, 28)


def test_valid_reading():
    data, errors = validate_reading(
        {"date": "2026-11-27", "time": "18:30", "kwh": "2.5", "appliance": "AC"}, today=TODAY)
    assert errors == []
    assert data["timestamp"] == datetime(2026, 11, 27, 18, 30)
    assert data["kwh"] == Decimal("2.500")
    assert data["appliance"] == "AC"


def test_time_and_appliance_are_optional():
    data, errors = validate_reading({"date": "2026-11-28", "kwh": "1"}, today=TODAY)
    assert errors == []
    assert data["timestamp"] == datetime(2026, 11, 28, 0, 0)
    assert data["appliance"] is None


def test_rejects_bad_kwh():
    for bad in ["", "abc", "0", "-3", "nan", "999999999"]:
        _, errors = validate_reading({"date": "2026-11-28", "kwh": bad}, today=TODAY)
        assert errors, f"kwh={bad!r} should be rejected"


def test_rejects_future_and_invalid_dates():
    _, errors = validate_reading({"date": "2026-12-01", "kwh": "1"}, today=TODAY)
    assert "Date can't be in the future." in errors
    _, errors = validate_reading({"date": "28/11/2026", "kwh": "1"}, today=TODAY)
    assert "Enter a valid date." in errors


def test_registration_validation():
    assert validate_registration("Nav", "nav@example.com", "secret123", "secret123") == []
    errors = validate_registration("", "not-an-email", "short", "different")
    assert len(errors) == 4
