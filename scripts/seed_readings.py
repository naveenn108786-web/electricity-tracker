"""Insert sample readings so the Grafana charts have data.

Run it inside the web container:

    docker compose run --rm web python -m scripts.seed_readings --email you@example.com

Options:
    --email   add readings to this existing account. Without it, a
              "Demo User" (demo@example.local) is created with a random
              password that is printed once.
    --days    how many days back to generate (default 30)
    --clear   delete this user's earlier sample readings first

Sample readings are stored with source = 'simulated', so they never mix up
with readings you typed in by hand.
"""
import argparse
import random
import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal

from werkzeug.security import generate_password_hash

# (appliance, typical kWh per reading, readings per day, hour of day it runs)
APPLIANCES = [
    ("Air conditioner", 3.5, 1, 14),
    ("Refrigerator", 1.4, 1, 0),
    ("Geyser", 2.0, 1, 7),
    ("Washing machine", 0.9, 0.4, 10),
    ("Lights", 0.6, 1, 19),
    ("TV", 0.4, 1, 21),
    ("Fan", 0.7, 1, 23),
]

DEMO_EMAIL = "demo@example.local"


def generate_readings(days, end=None, rng=None, now=None):
    """Return a list of (appliance, datetime, Decimal kWh) for `days` days."""
    rng = rng or random.Random()
    now = now or datetime.now()
    end = end or now.date()
    rows = []
    for offset in range(days - 1, -1, -1):
        day = end - timedelta(days=offset)
        weekend = 1.25 if day.weekday() >= 5 else 1.0
        for name, kwh, per_day, hour in APPLIANCES:
            if rng.random() > per_day:
                continue
            value = kwh * weekend * rng.uniform(0.7, 1.3)
            at = datetime.combine(day, time(hour, rng.choice([0, 15, 30, 45])))
            if at > now:  # no readings from later today
                continue
            rows.append((name, at, Decimal(str(round(value, 3)))))
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--clear", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.days <= 366:
        parser.error("--days must be between 1 and 366")

    from app import create_app
    from app.db import execute, query
    from app.readings import get_or_create_appliance
    from app.timeutil import local_now
    from app.usage import check_limits

    app = create_app()
    with app.app_context():
        if args.email:
            user = query("SELECT id, name FROM users WHERE email = %s",
                         (args.email.strip().lower(),), one=True)
            if not user:
                raise SystemExit(f"No account with email {args.email}. Register it in the app first.")
        else:
            user = query("SELECT id, name FROM users WHERE email = %s", (DEMO_EMAIL,), one=True)
            if not user:
                password = secrets.token_urlsafe(9)
                execute("INSERT INTO users (name, email, password_hash) VALUES (%s, %s, %s)",
                        ("Demo User", DEMO_EMAIL, generate_password_hash(password)))
                user = query("SELECT id, name FROM users WHERE email = %s", (DEMO_EMAIL,), one=True)
                print(f"Created demo account: {DEMO_EMAIL} / password: {password}")

        if args.clear:
            execute("DELETE FROM readings WHERE user_id = %s AND source = 'simulated'", (user["id"],))

        appliance_ids = {}
        rows = generate_readings(args.days, now=local_now())
        for name, at, kwh in rows:
            if name not in appliance_ids:
                appliance_ids[name] = get_or_create_appliance(user["id"], name)
            execute(
                """INSERT INTO readings (user_id, appliance_id, timestamp, kwh, source)
                   VALUES (%s, %s, %s, %s, 'simulated')""",
                (user["id"], appliance_ids[name], at, kwh),
            )
        alerts = []
        for day in sorted({at.date() for _, at, _ in rows}):
            alerts += check_limits(user["id"], day)
        total = sum(k for _, _, k in rows)
        print(f"Added {len(rows)} sample readings ({total} kWh over {args.days} days) for {user['name']}.")
        if alerts:
            print(f"{len(alerts)} limit alert(s) raised - see the dashboard.")


if __name__ == "__main__":
    main()
