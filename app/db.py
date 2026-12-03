"""MySQL helpers: one connection per request, plus schema setup."""
import logging
import os
import ssl
import time
from contextlib import contextmanager
from functools import lru_cache

import pymysql
from flask import current_app, g

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "..", "db", "init.sql")
log = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _ssl_context(ca=""):
    """TLS that verifies the server certificate and host name.

    Uses the system CA store (enough for TiDB Cloud and most managed
    MySQL). DB_SSL_CA can add a provider's own CA, as PEM text or a path.
    """
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    if ca:
        if "BEGIN CERTIFICATE" in ca:
            ctx.load_verify_locations(cadata=ca)
        else:
            ctx.load_verify_locations(cafile=ca)
    return ctx


def connect_args(cfg):
    """pymysql.connect() arguments for an app config (shared with /metrics)."""
    args = dict(host=cfg["DB_HOST"], port=cfg["DB_PORT"], user=cfg["DB_USER"],
                password=cfg["DB_PASSWORD"], database=cfg["DB_NAME"])
    if cfg.get("DB_SSL"):
        args["ssl"] = _ssl_context(cfg.get("DB_SSL_CA", ""))
    return args


def get_connection():
    """Open a new connection using the app config."""
    return pymysql.connect(
        **connect_args(current_app.config),
        connect_timeout=5,
        autocommit=True,
        cursorclass=pymysql.cursors.DictCursor,
    )


def get_db():
    """Connection shared for the rest of the current request."""
    if "db" not in g:
        g.db = get_connection()
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def query(sql, params=(), one=False):
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    """Run an INSERT/UPDATE/DELETE and return the last inserted id."""
    with get_db().cursor() as cur:
        cur.execute(sql, params)
        return cur.lastrowid


@contextmanager
def transaction():
    """All query()/execute() calls inside run as one unit: either every
    change is saved, or (on any error) none is."""
    conn = get_db()
    conn.begin()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


# Changes to tables that already exist (CREATE TABLE IF NOT EXISTS won't
# touch them). Each entry: (check query returning a row if already done, change).
MIGRATIONS = [
    (
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'appliances' AND COLUMN_NAME = 'scene'""",
        "ALTER TABLE appliances ADD COLUMN scene VARCHAR(20) NULL AFTER room",
    ),
    (
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'readings' AND COLUMN_NAME = 'source'
           AND COLUMN_TYPE LIKE '%%3d-factory%%'""",
        """ALTER TABLE readings MODIFY source
           ENUM('manual', 'simulated', '3d', '3d-office', '3d-factory') NOT NULL DEFAULT 'manual'""",
    ),
    (   # step 8: CSV import
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'readings' AND COLUMN_NAME = 'source'
           AND COLUMN_TYPE LIKE '%%import%%'""",
        """ALTER TABLE readings MODIFY source
           ENUM('manual', 'simulated', '3d', '3d-office', '3d-factory', 'import')
           NOT NULL DEFAULT 'manual'""",
    ),
    (   # step 8: admins can deactivate accounts
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'users' AND COLUMN_NAME = 'is_active'""",
        "ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE AFTER role",
    ),
    (   # Alerts page: keep the numbers, not only the message text
        """SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
           AND TABLE_NAME = 'alerts' AND COLUMN_NAME = 'used_kwh'""",
        """ALTER TABLE alerts ADD COLUMN used_kwh DECIMAL(10,3) NULL AFTER message,
           ADD COLUMN limit_kwh DECIMAL(10,3) NULL AFTER used_kwh""",
    ),
]


def init_db():
    """Create tables from db/init.sql if they don't exist yet, then migrate."""
    with open(SCHEMA_FILE, encoding="utf-8") as f:
        sql = f.read()
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    conn = get_connection()
    try:
        with conn.cursor(pymysql.cursors.Cursor) as cur:
            # Several gunicorn workers start at once: let one set up the
            # schema (and the default tariff rows) while the others wait.
            try:
                cur.execute("SELECT GET_LOCK('electricity_tracker_init', 30)")
            except pymysql.MySQLError:
                pass
            for stmt in statements:
                cur.execute(stmt)
            for check, change in MIGRATIONS:
                if not cur.execute(check):
                    try:
                        cur.execute(change)
                    except pymysql.err.OperationalError as exc:
                        if exc.args[0] != 1060:  # another worker added the column first
                            raise
            from .scenes import sync_catalog
            sync_catalog(cur)
    finally:
        conn.close()   # also releases the lock


RETRY_SECONDS = 30


def ensure_schema():
    """Before each request: if startup couldn't create the tables, retry
    (at most every 30 seconds) until it works."""
    app = current_app._get_current_object()
    if not app.config["INIT_DB_ON_START"] or app.extensions.get("schema_ready"):
        return
    now = time.monotonic()
    if now - app.extensions.get("schema_last_try", -RETRY_SECONDS) < RETRY_SECONDS:
        return
    app.extensions["schema_last_try"] = now
    try:
        init_db()
        app.extensions["schema_ready"] = True
        log.info("Database schema ready.")
    except Exception as exc:
        log.warning("Database init failed again: %s", exc)


def init_app(app):
    app.before_request(ensure_schema)
    app.teardown_appcontext(close_db)
