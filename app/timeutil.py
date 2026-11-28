"""Local time for the app (APP_TIMEZONE, default Asia/Kolkata).

The container clock runs in UTC, so "today" must be worked out in the
user's timezone or the day would flip at 5:30 AM IST.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app


def local_now():
    tz = ZoneInfo(current_app.config.get("APP_TIMEZONE", "Asia/Kolkata"))
    return datetime.now(tz).replace(tzinfo=None)


def local_today():
    return local_now().date()
