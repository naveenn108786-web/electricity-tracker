"""MySQL helpers: one connection per request, plus schema setup."""
import os

import pymysql
from flask import current_app, g

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "..", "db", "init.sql")


def get_connection():
    """Open a new connection using the app config."""
    cfg = current_app.config
    return pymysql.connect(
        host=cfg["DB_HOST"],
        port=cfg["DB_PORT"],
        user=cfg["DB_USER"],
        password=cfg["DB_PASSWORD"],
        database=cfg["DB_NAME"],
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


def init_db():
    """Create tables from db/init.sql if they don't exist yet."""
    with open(SCHEMA_FILE, encoding="utf-8") as f:
        sql = f.read()
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    statements = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
    finally:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
