"""Unit tests for the sample-data generator (no database needed)."""
import random
from datetime import date

from scripts.seed_readings import APPLIANCES, generate_readings


def test_generates_readings_for_each_day():
    rows = generate_readings(7, end=date(2026, 11, 28), rng=random.Random(1))
    days = {at.date() for _, at, _ in rows}
    assert days == {date(2026, 11, d) for d in range(22, 29)}


def test_values_are_positive_and_known_appliances():
    names = {a[0] for a in APPLIANCES}
    for name, _, kwh in generate_readings(30, rng=random.Random(2)):
        assert name in names
        assert kwh > 0


def test_same_seed_gives_same_data():
    a = generate_readings(5, end=date(2026, 1, 5), rng=random.Random(42))
    b = generate_readings(5, end=date(2026, 1, 5), rng=random.Random(42))
    assert a == b
