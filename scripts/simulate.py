"""Fallback simulator: keeps posting realistic household readings to the
app through the JSON API until you stop it (Ctrl+C). Use it for a demo
when the 3D page can't be shown.

It logs in like a browser (login form, then the X-CSRF-Token header) and
posts to POST /api/readings with source "simulated". Only the Python
standard library is used, so it runs on your PC or in the web container.

    # in Docker (from the project folder; "web" is the app's service name)
    docker compose run --rm web python -m scripts.simulate --url http://web:5000 --email you@example.com

    # with Python on your PC, against the local app or the Render URL
    python scripts/simulate.py --url http://localhost:5000 --email you@example.com

The password is read from the SIM_PASSWORD environment variable, or asked
for (not echoed). It is never taken on the command line.

Options:
    --interval   seconds between posts (default 10)
    --minutes    minutes of use each post stands for (default 15), so a
                 short demo builds up a visible amount of kWh
    --count      stop after this many posts (default: run until Ctrl+C)
    --seed       random seed, for repeatable runs
"""
import argparse
import getpass
import http.cookiejar
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

def _hours(*ranges, on=1.0, off=0.0):
    """24 chances (one per hour) of being on: `on` inside the ranges,
    `off` elsewhere. (21, 29) wraps past midnight to 05:00."""
    chance = [off] * 24
    for start, end in ranges:
        for h in range(start, end):
            chance[h % 24] = on
    return chance


# name (same names as the 3D house, so the tips know the rated power),
# room, watts, and the chance it is on in each hour of the day.
APPLIANCES = [
    ("Air conditioner", "Bedroom", 1500, _hours((13, 17), (22, 29), on=0.65, off=0.05)),
    ("Refrigerator", "Kitchen", 150, [0.5] * 24),   # compressor runs about half the time
    ("Geyser", "Bathroom", 2000, _hours((6, 8), on=0.6)),
    ("Washing machine", "Utility", 500, _hours((9, 11), on=0.25)),
    ("Lights", "Living room", 60, _hours((18, 23), on=0.95)),
    ("Bedroom light", "Bedroom", 40, _hours((19, 23), on=0.8)),
    ("TV", "Living room", 100, _hours((19, 23), on=0.8)),
    ("Fan", "Living room", 75, _hours((11, 17), (21, 29), on=0.7)),
    ("Microwave", "Kitchen", 1200, _hours((7, 8), (13, 14), (20, 21), on=0.3)),
]

def local_now():
    """Now in APP_TIMEZONE (default Asia/Kolkata), so the AC runs in the
    afternoon even when the container clock is UTC. Falls back to the
    computer's own clock if the timezone database isn't installed."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(os.environ.get("APP_TIMEZONE", "Asia/Kolkata"))
        return datetime.now(tz).replace(tzinfo=None)
    except Exception:
        return datetime.now()


SHORT_RUNS = {"Microwave": 5}   # minutes it runs when on, at most
MIN_KWH = 0.001


def pick_readings(hour, minutes, rng):
    """Readings for one post: every appliance that is on at `hour`, with
    kWh = rated kW x time on x a little random variation."""
    readings = []
    for name, room, watts, chance in APPLIANCES:
        if rng.random() >= chance[hour]:
            continue
        on_minutes = min(minutes, SHORT_RUNS.get(name, minutes))
        kwh = round(watts / 1000 * on_minutes / 60 * rng.uniform(0.85, 1.15), 3)
        if kwh >= MIN_KWH:
            readings.append({"appliance": name, "room": room, "kwh": kwh,
                             "source": "simulated"})
    return readings


class LoginError(Exception):
    pass


class AppClient:
    """Talks to the app like a logged-in browser."""

    LOCAL_HOSTS = {"localhost", "127.0.0.1", "web"}

    def __init__(self, base_url, email, password, timeout=15):
        self.base = base_url.rstrip("/")
        self.email, self.password, self.timeout = email, password, timeout
        self.csrf = None
        handlers = [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
        if urllib.parse.urlparse(self.base).hostname in self.LOCAL_HOSTS:
            handlers.append(urllib.request.ProxyHandler({}))   # never send local traffic to a proxy
        self.opener = urllib.request.build_opener(*handlers)

    def _open(self, path, data=None, headers=None):
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        return self.opener.open(req, timeout=self.timeout)

    def _read(self, path, data=None, headers=None):
        with self._open(path, data, headers) as res:
            return res.geturl(), res.read().decode()

    @staticmethod
    def _token(html, pattern):
        match = re.search(pattern, html)
        return match.group(1) if match else None

    def login(self):
        _, html = self._read("/login")
        token = self._token(html, r'name="csrf_token" value="([^"]+)"')
        form = urllib.parse.urlencode({"csrf_token": token, "email": self.email,
                                       "password": self.password}).encode()
        try:
            url, _ = self._read("/login", data=form)
        except urllib.error.HTTPError as exc:   # the app answers 401 for a wrong password
            exc.close()
            raise LoginError("Login failed: check the email and password.") from exc
        if urllib.parse.urlparse(url).path == "/login":
            raise LoginError("Login failed: check the email and password.")
        _, page = self._read("/dashboard")
        self.csrf = self._token(page, r'<meta name="csrf-token" content="([^"]+)"')
        if not self.csrf:
            raise LoginError("Logged in, but the page had no CSRF token.")

    def post_readings(self, readings):
        """POST the readings; logs in again once if the session expired."""
        for attempt in (1, 2):
            body = json.dumps({"readings": readings}).encode()
            try:
                _, text = self._read("/api/readings", data=body, headers={
                    "Content-Type": "application/json", "X-CSRF-Token": self.csrf or ""})
                return json.loads(text)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")
                exc.close()   # free the connection before logging in again
                if exc.code in (400, 401) and attempt == 1:
                    self.login()
                    continue
                raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
        raise RuntimeError("unreachable")


def run(client, interval, minutes, count=None, rng=None, sleep=time.sleep,
        now=local_now, out=print, stats=None):
    """Post readings every `interval` seconds, `count` times (None = until
    Ctrl+C). Counts go into `stats` so they survive Ctrl+C."""
    rng = rng or random.Random()
    stats = stats if stats is not None else {}
    stats.setdefault("ticks", 0)
    stats.setdefault("saved", 0)
    stats.setdefault("kwh", 0.0)
    while count is None or stats["ticks"] < count:
        if stats["ticks"]:
            sleep(interval)
        stats["ticks"] += 1
        readings = pick_readings(now().hour, minutes, rng)
        if not readings:
            out(f"{now():%H:%M:%S}  nothing switched on this time")
            continue
        try:
            result = client.post_readings(readings)
        except (urllib.error.URLError, OSError, RuntimeError) as exc:
            out(f"{now():%H:%M:%S}  post failed, will retry next time: {exc}")
            continue
        stats["saved"] += result["saved"]
        stats["kwh"] += result["total_kwh"]
        names = ", ".join(r["appliance"] for r in readings)
        out(f"{now():%H:%M:%S}  +{result['total_kwh']:.3f} kWh ({names}); "
            f"today {result['today_kwh']:.2f} kWh")
        for alert in result.get("alerts", []):
            out(f"          ALERT: {alert}")
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:5000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--minutes", type=float, default=15)
    parser.add_argument("--count", type=int)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args(argv)
    if args.interval < 1 or not 0 < args.minutes <= 60:
        parser.error("--interval must be at least 1 and --minutes between 0 and 60.")

    password = os.environ.get("SIM_PASSWORD") or getpass.getpass(f"Password for {args.email}: ")
    client = AppClient(args.url, args.email, password)
    try:
        client.login()
    except (LoginError, urllib.error.URLError) as exc:
        sys.exit(f"Could not log in to {args.url}: {exc}")

    print(f"Posting to {args.url} every {args.interval:g}s "
          f"({args.minutes:g} min of use each). Ctrl+C to stop.")
    stats = {}
    try:
        run(client, args.interval, args.minutes, args.count,
            rng=random.Random(args.seed), stats=stats)
    except KeyboardInterrupt:
        pass
    print(f"\nStopped. Saved {stats.get('saved', 0)} readings, "
          f"{stats.get('kwh', 0.0):.3f} kWh in total.")


if __name__ == "__main__":
    main()
