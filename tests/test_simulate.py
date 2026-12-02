"""scripts/simulate.py: the fallback simulator that posts through the API."""
import random
import threading
from datetime import datetime

import pytest
from werkzeug.serving import make_server

from app.scenes import SCENES
from conftest import _connect, new_email, register
from scripts import simulate


def test_appliances_match_the_3d_house():
    house = {a["name"]: a["watts"] for a in SCENES["house"]["appliances"]}
    for name, _room, watts, chance in simulate.APPLIANCES:
        assert house[name] == watts, name
        assert len(chance) == 24 and all(0 <= c <= 1 for c in chance)


def test_readings_follow_the_hour_and_rated_power():
    rng = random.Random(7)
    night = [r for _ in range(200) for r in simulate.pick_readings(3, 15, rng)]
    assert {r["appliance"] for r in night} <= {"Air conditioner", "Refrigerator", "Fan"}
    evening = {r["appliance"] for _ in range(200) for r in simulate.pick_readings(20, 15, rng)}
    assert {"Lights", "TV"} <= evening and "Geyser" not in evening

    watts = {name: w for name, _room, w, _c in simulate.APPLIANCES}
    for hour in range(24):
        for r in simulate.pick_readings(hour, 15, rng):
            minutes = 5 if r["appliance"] == "Microwave" else 15
            full = watts[r["appliance"]] / 1000 * minutes / 60
            assert full * 0.85 - 0.001 <= r["kwh"] <= full * 1.15 + 0.001
            assert r["source"] == "simulated" and r["room"]


class FakeClient:
    def __init__(self, fail_first=False):
        self.posts, self.fail_first = [], fail_first

    def post_readings(self, readings):
        self.posts.append(readings)
        if self.fail_first and len(self.posts) == 1:
            raise OSError("connection refused")
        kwh = sum(r["kwh"] for r in readings)
        return {"saved": len(readings), "total_kwh": kwh, "today_kwh": kwh, "alerts": ["x"]}


def test_run_posts_every_interval_and_survives_errors():
    sleeps, lines = [], []
    client = FakeClient(fail_first=True)
    stats = simulate.run(client, interval=7, minutes=15, count=3, rng=random.Random(1),
                         sleep=sleeps.append, now=lambda: datetime(2026, 12, 2, 20, 0),
                         out=lines.append)
    assert sleeps == [7, 7]
    assert stats["ticks"] == 3 and len(client.posts) == 3
    assert stats["saved"] == sum(len(p) for p in client.posts[1:])   # first post failed
    assert any("post failed" in line for line in lines)
    assert any("ALERT" in line for line in lines)


@pytest.fixture
def live_server(db_app):
    server = make_server("127.0.0.1", 0, db_app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_end_to_end_through_the_api(live_server, db_client, db_config):
    email = new_email()
    register(db_client, email)

    with pytest.raises(simulate.LoginError):
        simulate.AppClient(live_server, email, "wrong-password").login()

    client = simulate.AppClient(live_server, email, "secret123")
    client.login()
    stats = simulate.run(client, interval=0, minutes=15, count=3, rng=random.Random(3),
                         sleep=lambda s: None, now=lambda: datetime(2026, 12, 2, 20, 0),
                         out=lambda line: None)
    assert stats["saved"] > 0

    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("""SELECT COUNT(*), COALESCE(SUM(r.kwh), 0), COUNT(DISTINCT r.source),
                              MIN(r.source), COUNT(r.appliance_id)
                       FROM readings r JOIN users u ON u.id = r.user_id
                       WHERE u.email = %s""", (email,))
        count, kwh, sources, source, with_appliance = cur.fetchone()
    conn.close()
    assert count == stats["saved"] == with_appliance
    assert (sources, source) == (1, "simulated")
    assert float(kwh) == pytest.approx(stats["kwh"], abs=0.001)


def test_logs_in_again_when_the_session_expires(live_server, db_client):
    email = new_email()
    register(db_client, email)
    client = simulate.AppClient(live_server, email, "secret123")
    client.login()
    for handler in client.opener.handlers:          # forget the session cookie
        if hasattr(handler, "cookiejar"):
            handler.cookiejar.clear()
    result = client.post_readings([{"kwh": 0.5, "source": "simulated"}])
    assert result["saved"] == 1
