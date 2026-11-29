"""Prometheus metrics, served at GET /metrics.

Multiple gunicorn workers
-------------------------
Each gunicorn worker is a separate process with its own memory, so a plain
in-memory counter would only show the worker that happened to answer the
scrape. We use prometheus_client's *multiprocess mode*: when the environment
variable PROMETHEUS_MULTIPROC_DIR is set (the Dockerfile sets it), every
worker writes its counters/histograms to small files in that directory and
/metrics adds them up across all workers. gunicorn.conf.py empties the
directory when gunicorn starts and tells prometheus_client when a worker
exits. Without the variable (local `flask run`, CI) the normal in-process
registry is used, so the same code works everywhere.

Safe to expose
--------------
In production set METRICS_TOKEN; /metrics then needs that token (see
_authorized). Locally it is open so the compose Prometheus can scrape it.

Labels are limited to: HTTP method, the URL *rule* (e.g.
"/appliances/<int:appliance_id>/edit", never the real path or query string),
status code, reading source, alert kind and login result. No user ids,
names, emails, IPs or config values are ever used as labels or values.
DB status and recorded kWh are aggregate numbers computed at scrape time.
"""
import hmac
import os
import time

import pymysql
from flask import Blueprint, Response, current_app, g, request
from prometheus_client import (CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry,
                               Counter, Histogram, generate_latest)
from prometheus_client.core import GaugeMetricFamily

from .db import connect_args
from .scenes import SCENE_SOURCES

MULTIPROC = bool(os.environ.get("PROMETHEUS_MULTIPROC_DIR"))

REQUESTS = Counter("http_requests", "HTTP requests handled.",
                   ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Time spent handling HTTP requests.",
                    ["method", "endpoint", "status"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10))
READINGS_POSTED = Counter("electricity_readings_posted", "Readings saved, by source.", ["source"])
ALERTS_FIRED = Counter("electricity_alerts_fired", "Limit alerts raised, by kind.", ["kind"])
LOGINS = Counter("electricity_logins", "Login attempts, by result.", ["result"])
REGISTRATIONS = Counter("electricity_registrations", "New accounts registered.")

# Start every known label at 0 so the series exist (and rate() works) before
# the first login, reading or alert.
for _result in ("success", "failure"):
    LOGINS.labels(_result)
for _kind in ("daily", "monthly"):
    ALERTS_FIRED.labels(_kind)
for _source in ("manual", "simulated", *sorted(SCENE_SOURCES), "import"):
    READINGS_POSTED.labels(_source)

bp = Blueprint("metrics", __name__)


class DatabaseCollector:
    """DB up/down and kWh recorded, measured fresh on every scrape.

    Uses the config of the app that is serving the /metrics request."""

    def describe(self):
        # Names only, so registering this never touches the database.
        return [GaugeMetricFamily("electricity_db_up", ""),
                GaugeMetricFamily("electricity_recorded_kwh", "", labels=["source"])]

    def collect(self):
        up = GaugeMetricFamily("electricity_db_up", "1 if the app can reach MySQL, else 0.")
        kwh = GaugeMetricFamily("electricity_recorded_kwh",
                                "Total kWh stored in the readings table, by source.",
                                labels=["source"])
        try:
            conn = pymysql.connect(**connect_args(current_app.config),
                                   connect_timeout=2, read_timeout=5)
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT source, COALESCE(SUM(kwh), 0) FROM readings GROUP BY source")
                    rows = cur.fetchall()
            finally:
                conn.close()
            up.add_metric([], 1)
            for source, total in rows:
                kwh.add_metric([source], float(total))
        except Exception:  # any DB problem just means "down"
            up.add_metric([], 0)
        yield up
        yield kwh


_DB_COLLECTOR = DatabaseCollector()
if not MULTIPROC:
    # Single process: the metrics above already live in the default registry.
    REGISTRY.register(_DB_COLLECTOR)


def _registry():
    if not MULTIPROC:
        return REGISTRY
    # Multiprocess: a fresh registry per scrape that sums every worker's files.
    from prometheus_client import multiprocess
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    registry.register(_DB_COLLECTOR)
    return registry


def _authorized():
    """With METRICS_TOKEN set (production), require it as
    `Authorization: Bearer <token>` or `?token=<token>`. Without it, /metrics
    stays open for the local docker compose Prometheus."""
    expected = current_app.config.get("METRICS_TOKEN") or ""
    if not expected:
        return True
    header = request.headers.get("Authorization", "")
    sent = header[7:].strip() if header.startswith("Bearer ") else request.args.get("token", "")
    return hmac.compare_digest(sent.encode(), expected.encode())


@bp.route("/metrics")
def metrics():
    if not _authorized():
        return Response("Unauthorized\n", status=401, mimetype="text/plain",
                        headers={"WWW-Authenticate": 'Bearer realm="metrics"'})
    return Response(generate_latest(_registry()), mimetype=CONTENT_TYPE_LATEST)


def _start_timer():
    g._metrics_start = time.perf_counter()


def _record(response):
    rule = request.url_rule.rule if request.url_rule else "unmatched"
    labels = (request.method, rule, str(response.status_code))
    REQUESTS.labels(*labels).inc()
    start = g.pop("_metrics_start", None)
    if start is not None:
        LATENCY.labels(*labels).observe(time.perf_counter() - start)
    return response


def init_app(app):
    # Registered before the other hooks so the timer starts first.
    app.before_request(_start_timer)
    app.after_request(_record)
    app.register_blueprint(bp)
