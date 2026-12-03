"""Shared pytest fixtures.

Unit tests need no database. Tests marked with the `db` fixture talk to the
real MySQL from docker compose and are skipped when it isn't reachable.
Every test user gets an @pytest.local email and is deleted afterwards.
"""
import os
import re
import uuid

import pymysql
import pytest

from app import create_app

TEST_EMAIL_DOMAIN = "pytest.local"
MAX_TEST_ID = 250


def pytest_collection_modifyitems(items):
    """Refuse very long test names. Parametrized tests are named after their
    data unless given an id, and a 1 MB name in the `pytest -v` log stalled
    GitHub Actions for half an hour. Use pytest.param(..., id="short-name")."""
    long_ids = [item.nodeid[:80] + "..." for item in items if len(item.nodeid) > MAX_TEST_ID]
    if long_ids:
        raise pytest.UsageError(
            f"Test names longer than {MAX_TEST_ID} characters (give them an id=):\n"
            + "\n".join(long_ids))


def _db_config():
    return dict(
        DB_HOST=os.environ.get("DB_HOST", "localhost"),
        DB_PORT=int(os.environ.get("DB_PORT", "3306")),
        DB_NAME=os.environ.get("MYSQL_DATABASE", ""),
        DB_USER=os.environ.get("MYSQL_USER", ""),
        DB_PASSWORD=os.environ.get("MYSQL_PASSWORD", ""),
    )


def _connect(cfg):
    return pymysql.connect(host=cfg["DB_HOST"], port=cfg["DB_PORT"],
                           user=cfg["DB_USER"], password=cfg["DB_PASSWORD"],
                           database=cfg["DB_NAME"], connect_timeout=3,
                           autocommit=True)


@pytest.fixture
def app():
    """App with no database (unreachable host), for unit tests."""
    return create_app({
        "SECRET_KEY": "test-secret",
        "TESTING": True,
        "INIT_DB_ON_START": False,
        "DB_HOST": "127.0.0.1",
        "DB_PORT": 1,
    })


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture(scope="session")
def db_config():
    cfg = _db_config()
    try:
        _connect(cfg).close()
    except Exception as exc:
        msg = f"MySQL not reachable ({exc}); run tests with docker compose"
        if os.environ.get("REQUIRE_DB") == "1":  # set in CI
            pytest.fail(msg)
        pytest.skip(msg)
    return cfg


@pytest.fixture
def db_app(db_config):
    """App connected to the real MySQL database."""
    application = create_app({"SECRET_KEY": "test-secret", "TESTING": True,
                              "INIT_DB_ON_START": True, **db_config})
    yield application
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM users WHERE email LIKE %s", (f"%@{TEST_EMAIL_DOMAIN}",))
    conn.close()


@pytest.fixture
def db_client(db_app):
    return db_app.test_client()


def csrf(client, path):
    """GET a page and return the CSRF token from its form."""
    html = client.get(path).get_data(as_text=True)
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match, f"no csrf token on {path}"
    return match.group(1)


def new_email():
    return f"user-{uuid.uuid4().hex[:10]}@{TEST_EMAIL_DOMAIN}"


def register(client, email, password="secret123", name="Test User"):
    return client.post("/register", data={
        "csrf_token": csrf(client, "/register"), "name": name, "email": email,
        "password": password, "confirm": password,
    })


def login(client, email, password="secret123"):
    return client.post("/login", data={
        "csrf_token": csrf(client, "/login"), "email": email, "password": password,
    })


def logout(client):
    # Any page with the sidebar holds the logout form's token.
    return client.post("/logout", data={"csrf_token": csrf(client, "/readings/")})
