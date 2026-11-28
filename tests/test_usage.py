"""Unit tests for bill calculation, tariff and limit validation (no database)."""
from decimal import Decimal

from app.usage import compute_bill, level, validate_limits, validate_slabs

D = Decimal
DEFAULT_SLABS = [
    {"from_unit": 0, "to_unit": 100, "rate": D("3.00")},
    {"from_unit": 100, "to_unit": 200, "rate": D("4.50")},
    {"from_unit": 200, "to_unit": 300, "rate": D("6.00")},
    {"from_unit": 300, "to_unit": 500, "rate": D("7.50")},
    {"from_unit": 500, "to_unit": None, "rate": D("9.00")},
]


def test_bill_zero_units():
    total, breakdown = compute_bill(0, DEFAULT_SLABS)
    assert total == D("0.00") and breakdown == []


def test_bill_inside_first_slab():
    total, _ = compute_bill(D("50"), DEFAULT_SLABS)
    assert total == D("150.00")


def test_bill_across_slabs():
    # 100*3 + 50*4.50 = 300 + 225
    total, breakdown = compute_bill(D("150"), DEFAULT_SLABS)
    assert total == D("525.00")
    assert [b["units"] for b in breakdown] == [D("100"), D("50")]


def test_bill_in_open_ended_slab():
    # 300 + 450 + 600 + 1500 + 150*9
    total, breakdown = compute_bill(D("650"), DEFAULT_SLABS)
    assert total == D("4200.00")
    assert breakdown[-1]["units"] == D("150")


def test_bill_with_fractional_units():
    total, _ = compute_bill(D("100.5"), DEFAULT_SLABS)
    assert total == D("302.25")


def test_valid_slabs():
    slabs, errors = validate_slabs([("0", "100", "3"), ("100", "", "5")])
    assert errors == []
    assert slabs[1]["to_unit"] is None


def test_slab_rules():
    cases = {
        "must start at 0": [("10", "", "3")],
        "gap between slabs": [("0", "100", "3"), ("150", "", "5")],
        "last must be open": [("0", "100", "3")],
        "open slab in middle": [("0", "", "3"), ("100", "", "5")],
        "to below from": [("0", "100", "3"), ("100", "50", "5"), ("50", "", "6")],
        "negative rate": [("0", "", "-1")],
        "not a number": [("0", "", "abc")],
    }
    for name, rows in cases.items():
        _, errors = validate_slabs(rows)
        assert errors, name


def test_blank_slab_rows_are_ignored():
    slabs, errors = validate_slabs([("0", "", "3"), ("", "", "")])
    assert errors == [] and len(slabs) == 1


def test_validate_limits():
    data, errors = validate_limits({"daily_kwh": "10", "monthly_kwh": ""})
    assert errors == []
    assert data == {"daily_kwh": D("10.000"), "monthly_kwh": None}
    _, errors = validate_limits({"daily_kwh": "-5", "monthly_kwh": "abc"})
    assert len(errors) == 2


def test_level_colours():
    assert level(D("5"), None) is None
    assert level(D("5"), D("10")) == "green"
    assert level(D("8"), D("10")) == "amber"
    assert level(D("10.5"), D("10")) == "red"
