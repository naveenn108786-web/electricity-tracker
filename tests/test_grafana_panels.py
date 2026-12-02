"""Grafana Electricity Usage dashboard: the Monthly cost and Peak hours
panels. Their SQL is run against the real MySQL, with Grafana's macros
filled in, using readings in 2001 that no other test touches."""
import json
from decimal import Decimal
from pathlib import Path

import pymysql
import pytest

from conftest import _connect, new_email, register

DASHBOARD = Path(__file__).resolve().parent.parent / "grafana/dashboards/electricity-usage.json"
ALL_SOURCES = "'manual','simulated','3d','3d-office','3d-factory','import'"


def panels():
    return {p["title"]: p for p in json.loads(DASHBOARD.read_text(encoding="utf-8"))["panels"]}


def test_new_panels_exist_and_use_source_variable():
    found = panels()
    for title in ("Monthly cost (₹)", "Peak hours (kWh by hour of day)"):
        sql = found[title]["targets"][0]["rawSql"]
        assert "source IN ($source)" in sql, title
    assert found["Monthly cost (₹)"]["fieldConfig"]["defaults"]["unit"] == "currencyINR"


def test_panels_do_not_overlap():
    cells = set()
    for p in panels().values():
        g = p["gridPos"]
        for x in range(g["x"], g["x"] + g["w"]):
            for y in range(g["y"], g["y"] + g["h"]):
                assert (x, y) not in cells, p["title"]
                cells.add((x, y))
    ids = [p["id"] for p in panels().values()]
    assert len(ids) == len(set(ids))


def run(db_config, title, start, end, sources=ALL_SOURCES):
    sql = panels()[title]["targets"][0]["rawSql"]
    sql = (sql.replace("$__timeFrom()", f"'{start}'")
              .replace("$__timeTo()", f"'{end}'")
              .replace("$source", sources)
              .replace("$__timeFilter(r.timestamp)",
                       f"r.timestamp BETWEEN '{start}' AND '{end}'"))
    sql = "\n".join(line.split("--")[0] for line in sql.splitlines())  # drop SQL comments
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute(sql)   # no parameters, so % needs no escaping
        rows = cur.fetchall()
    conn.close()
    return rows


@pytest.fixture
def old_readings(db_client, db_config):
    """Two test users with readings in Jan and Feb 2001."""
    ids = []
    for _ in range(2):
        email = new_email()
        register(db_client, email)
        conn = _connect(db_config)
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            ids.append(cur.fetchone()[0])
        conn.close()
    a, b = ids
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO readings (user_id, timestamp, kwh, source) VALUES (%s, %s, %s, %s)",
            [(a, "2001-01-10 14:00:00", 100, "simulated"),
             (a, "2001-01-11 14:30:00", 50, "simulated"),
             (b, "2001-01-12 00:00:00", 60, "manual"),     # no time typed in
             (a, "2001-02-03 09:15:00", 30, "3d")])
    conn.close()


def bill(db_config, kwh):
    from app.usage import compute_bill
    conn = _connect(db_config)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("SELECT from_unit, to_unit, rate FROM tariff_slabs")
        slabs = cur.fetchall()
    conn.close()
    return compute_bill(Decimal(kwh), slabs)[0]


def close(a, b):
    return abs(Decimal(a) - Decimal(b)) <= Decimal("0.02")


def test_monthly_cost_is_sum_of_each_users_slab_bill(db_config, old_readings):
    # 'from' in the middle of January still counts the whole of January.
    rows = run(db_config, "Monthly cost (₹)", "2001-01-20 00:00:00", "2001-02-28 23:59:59")
    assert [r[0] for r in rows] == ["Jan 2001", "Feb 2001"]
    # Slabs apply per user: 150 + 60 is not billed as one 210 kWh bill.
    assert close(rows[0][1], bill(db_config, 150) + bill(db_config, 60))
    assert close(rows[1][1], bill(db_config, 30))


def test_monthly_cost_respects_source_filter(db_config, old_readings):
    rows = run(db_config, "Monthly cost (₹)", "2001-01-01 00:00:00", "2001-02-28 23:59:59",
               sources="'simulated'")
    assert [r[0] for r in rows] == ["Jan 2001"]
    assert close(rows[0][1], bill(db_config, 150))


def test_peak_hours(db_config, old_readings):
    rows = run(db_config, "Peak hours (kWh by hour of day)",
               "2001-01-01 00:00:00", "2001-02-28 23:59:59")
    assert [r[0] for r in rows] == [f"{h:02d}h" for h in range(24)]
    kwh = {r[0]: Decimal(r[1]) for r in rows}
    assert kwh["14h"] == 150 and kwh["09h"] == 30
    assert kwh["00h"] == 0          # the manual reading with no time is left out
    assert sum(kwh.values()) == 180

    only_3d = run(db_config, "Peak hours (kWh by hour of day)",
                  "2001-01-01 00:00:00", "2001-02-28 23:59:59", sources="'3d'")
    assert sum(Decimal(r[1]) for r in only_3d) == 30
