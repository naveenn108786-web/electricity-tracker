"""Energy-saving tips: the rules (no database) and the dashboard card."""
from datetime import date
from decimal import Decimal as D

from app.tips import build_tips, saving_from_top
from app.usage import compute_bill

SLABS = [{"from_unit": D(0), "to_unit": D(100), "rate": D("3.00")},
         {"from_unit": D(100), "to_unit": D(200), "rate": D("4.50")},
         {"from_unit": D(200), "to_unit": None, "rate": D("6.00")}]


def stats(**over):
    base = {"today": date(2026, 11, 15), "days_in_month": 30, "today_kwh": D("4"),
            "month_kwh": D("90"), "prev_same_kwh": D("90"), "peak_kwh": D("20"),
            "top": {"name": "Air conditioner", "kwh": D("45"), "rated_kw": D("1.5")},
            "daily_limit": None, "monthly_limit": D("250"), "slabs": SLABS}
    base.update(over)
    return base


def titles(s):
    return [t["title"] for t in build_tips(s)]


def test_always_three_tips_even_without_data():
    tips = build_tips(stats(month_kwh=D(0), today_kwh=D(0), peak_kwh=D(0), prev_same_kwh=D(0),
                            top=None, monthly_limit=None))
    assert len(tips) == 3
    assert tips[0]["title"] == "Add your first readings"
    assert all(t["kind"] in ("warn", "good", "info") and t["why"] for t in tips)


def test_saving_uses_rated_power():
    # Nav's case: the AC used 113.59 kWh this month and is rated 1.5 kW.
    s = stats(month_kwh=D("200"), top={"name": "Air conditioner", "kwh": D("113.59"),
                                       "rated_kw": D("1.5")})
    saving = saving_from_top(s)
    assert saving["kwh"] == D("45.0")                       # 1.5 kW x 1 h x 30 days
    assert saving["capped"] is False
    # Month projected to 200/15*30 = 400 kWh; 45 kWh comes off the 6.00 slab.
    before, _ = compute_bill(D(400), SLABS)
    after, _ = compute_bill(D(355), SLABS)
    assert saving["money"] == before - after == D("270.00")
    tip = next(t for t in build_tips(s) if t["title"].startswith("Cut"))
    assert "45.0 kWh" in tip["text"] and "₹270" in tip["text"]
    assert "113.6 kWh" not in tip["text"]
    assert tip["why"].startswith("Rated 1.5 kW × 1 hour × 30 days = 45.0 kWh")
    assert "capped" not in tip["why"]


def test_saving_capped_at_actual_usage():
    # Rated 2 kW x 30 days = 60 kWh, but it only used 12.5 kWh this month.
    s = stats(top={"name": "Geyser", "kwh": D("12.5"), "rated_kw": D("2")})
    saving = saving_from_top(s)
    assert saving["kwh"] == D("12.5") and saving["capped"] is True
    tip = next(t for t in build_tips(s) if t["title"].startswith("Cut"))
    assert "12.5 kWh" in tip["text"]
    assert "Rated 2 kW" in tip["why"]
    assert "capped at the 12.50 kWh it actually used this month" in tip["why"]


def test_saving_never_exceeds_appliance_usage():
    for kwh in ("0.5", "45", "44.99", "45.01", "500"):
        s = stats(top={"name": "AC", "kwh": D(kwh), "rated_kw": D("1.5")})
        assert saving_from_top(s)["kwh"] <= D(kwh)


def test_unknown_rated_power_gives_no_saving():
    s = stats(top={"name": "Kettle", "kwh": D("40"), "rated_kw": None})
    assert saving_from_top(s) is None
    tip = next(t for t in build_tips(s, limit=10) if "Kettle" in t["title"])
    assert tip["title"] == "Kettle uses the most"
    assert "₹" not in tip["text"] and "No rated power" in tip["why"]


def test_limit_tips_come_first():
    assert titles(stats(today_kwh=D("9"), daily_limit=D("10")))[0] == "Close to your daily limit"
    assert titles(stats(today_kwh=D("12"), daily_limit=D("10")))[0] == "Over your daily limit"
    over_month = titles(stats(month_kwh=D("260"), monthly_limit=D("250")))
    assert over_month[0] == "Over your monthly limit"
    assert "Close to your daily limit" not in titles(stats(today_kwh=D("5"), daily_limit=D("10")))


def test_peak_hours_rule():
    assert "Shift use away from 6–10 PM" in titles(stats(peak_kwh=D("40")))      # 44%
    good = build_tips(stats(peak_kwh=D("9"), top=None), limit=10)                # 10%
    assert any(t["title"] == "Good peak-hour habits" for t in good)


def test_month_comparison_rule():
    up = build_tips(stats(prev_same_kwh=D("60")), limit=10)                     # +50%
    assert any(t["title"] == "Up 50% on last month" for t in up)
    down = build_tips(stats(prev_same_kwh=D("120")), limit=10)                  # -25%
    assert any(t["title"] == "Down 25% on last month" for t in down)
    same = build_tips(stats(prev_same_kwh=D("88")), limit=10)                   # ~2%: not worth a tip
    assert not any("last month" in t["title"] for t in same)


def test_suggests_monthly_limit_when_missing():
    tips = build_tips(stats(monthly_limit=None), limit=10)
    tip = next(t for t in tips if t["title"] == "Set a monthly limit")
    assert "180 kWh" in tip["text"] and "162 kWh" in tip["text"]               # pace 180, minus 10%


def test_priority_order():
    s = stats(today_kwh=D("9"), daily_limit=D("10"), peak_kwh=D("40"), prev_same_kwh=D("60"))
    assert titles(s) == ["Close to your daily limit", "Cut Air conditioner by 1 hour a day",
                         "Shift use away from 6–10 PM"]


# ---------- Dashboard card (database) ----------

def test_dashboard_shows_tips(db_client):
    from conftest import csrf, login, new_email, register
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    page = db_client.get("/dashboard").get_data(as_text=True)
    assert "Tips for you" in page and "Add your first readings" in page
    db_client.post("/readings/new", data={"csrf_token": csrf(db_client, "/readings/new"),
                                          "date": date.today().isoformat(), "time": "19:00",
                                          "kwh": "3", "appliance": "Geyser"})
    page = db_client.get("/dashboard").get_data(as_text=True)
    assert "Cut Geyser by 1 hour a day" in page
    assert "Rated 2 kW" in page                          # from the appliance catalog
    assert "capped at the 3.00 kWh it actually used" in page
