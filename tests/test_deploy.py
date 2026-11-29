"""Tests for the Render deployment settings (step 10)."""
import importlib.util
import os
import ssl

import pytest

from app import create_app
from app.db import connect_args

STRONG_SECRET = "x" * 40
NO_DB = {"TESTING": True, "INIT_DB_ON_START": False, "DB_HOST": "127.0.0.1", "DB_PORT": 1}


@pytest.fixture
def clean_env(monkeypatch):
    """No deployment variables leak in from the test machine."""
    for name in ("RENDER", "APP_ENV", "SESSION_COOKIE_SECURE", "METRICS_TOKEN", "DB_SSL",
                 "DB_SSL_CA", "DB_NAME", "DB_USER", "DB_PASSWORD", "PORT", "WEB_WORKERS"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


# ---------- /healthz ----------

def test_healthz_down_without_db(client):
    resp = client.get("/healthz")
    assert resp.status_code == 503
    assert resp.get_json() == {"status": "error", "database": "down"}
    assert resp.headers["Cache-Control"] == "no-store"


def test_healthz_ok_with_db(db_client):
    resp = db_client.get("/healthz")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok", "database": "up"}


def test_health_hides_error_detail_in_production(clean_env):
    clean_env.setenv("RENDER", "true")
    app = create_app({"SECRET_KEY": STRONG_SECRET, **NO_DB})
    body = app.test_client().get("/health").get_json()
    assert body == {"status": "error", "database": "unreachable"}


# ---------- /metrics token ----------

@pytest.fixture
def token_client():
    app = create_app({"SECRET_KEY": "test-secret", "METRICS_TOKEN": "metrics-abc-123", **NO_DB})
    return app.test_client()


def test_metrics_needs_token_when_set(token_client):
    resp = token_client.get("/metrics")
    assert resp.status_code == 401
    assert "Bearer" in resp.headers["WWW-Authenticate"]
    assert "http_requests_total" not in resp.get_data(as_text=True)


@pytest.mark.parametrize("kwargs", [
    {"headers": {"Authorization": "Bearer wrong"}},
    {"headers": {"Authorization": "Basic metrics-abc-123"}},
    {"query_string": {"token": "wrong"}},
    {"query_string": {"token": ""}},
])
def test_metrics_wrong_token(token_client, kwargs):
    assert token_client.get("/metrics", **kwargs).status_code == 401


def test_metrics_bearer_token(token_client):
    resp = token_client.get("/metrics", headers={"Authorization": "Bearer metrics-abc-123"})
    assert resp.status_code == 200
    assert "electricity_db_up" in resp.get_data(as_text=True)


def test_metrics_query_token(token_client):
    resp = token_client.get("/metrics?token=metrics-abc-123")
    assert resp.status_code == 200


def test_metrics_open_without_token(client):
    assert client.get("/metrics").status_code == 200


# ---------- Production safety ----------

def test_local_defaults(clean_env):
    app = create_app({"SECRET_KEY": "dev", **NO_DB})
    assert app.config["PRODUCTION"] is False
    assert app.config["SESSION_COOKIE_SECURE"] is False
    assert app.debug is False


def test_render_turns_on_secure_cookies(clean_env):
    clean_env.setenv("RENDER", "true")
    app = create_app({"SECRET_KEY": STRONG_SECRET, **NO_DB})
    assert app.config["PRODUCTION"] is True
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.debug is False


@pytest.mark.parametrize("secret", ["short", "change-me-to-a-long-random-string-0123456789"])
def test_production_rejects_weak_secret(clean_env, secret):
    clean_env.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app({"SECRET_KEY": secret, **NO_DB})


def test_production_needs_secret(clean_env):
    clean_env.setenv("RENDER", "true")
    clean_env.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app(NO_DB)


def test_production_trusts_render_https_proxy(clean_env):
    clean_env.setenv("RENDER", "true")
    app = create_app({"SECRET_KEY": STRONG_SECRET, **NO_DB})
    resp = app.test_client().get("/", headers={"X-Forwarded-Proto": "https",
                                               "X-Forwarded-Host": "tracker.onrender.com"})
    assert resp.status_code == 302
    assert resp.headers["Location"] in ("/login", "https://tracker.onrender.com/login")
    # ProxyFix is installed around the WSGI app
    assert type(app.wsgi_app).__name__ == "ProxyFix"


# ---------- External database settings ----------

def test_db_names_prefer_render_variables(clean_env):
    clean_env.setenv("MYSQL_DATABASE", "compose_db")
    clean_env.setenv("MYSQL_USER", "compose_user")
    clean_env.setenv("DB_NAME", "cloud_db")
    clean_env.setenv("DB_USER", "cloud_user")
    clean_env.setenv("DB_PASSWORD", "cloud_pw")
    clean_env.setenv("DB_PORT", "4000")
    app = create_app({"SECRET_KEY": "dev", "TESTING": True, "INIT_DB_ON_START": False})
    cfg = app.config
    assert (cfg["DB_NAME"], cfg["DB_USER"], cfg["DB_PASSWORD"], cfg["DB_PORT"]) == \
        ("cloud_db", "cloud_user", "cloud_pw", 4000)


def test_db_names_fall_back_to_compose_variables(clean_env):
    clean_env.setenv("MYSQL_DATABASE", "compose_db")
    clean_env.setenv("MYSQL_USER", "compose_user")
    app = create_app({"SECRET_KEY": "dev", "TESTING": True, "INIT_DB_ON_START": False})
    assert (app.config["DB_NAME"], app.config["DB_USER"]) == ("compose_db", "compose_user")


def test_no_tls_by_default():
    args = connect_args({"DB_HOST": "h", "DB_PORT": 3306, "DB_USER": "u",
                         "DB_PASSWORD": "p", "DB_NAME": "d"})
    assert "ssl" not in args


def test_tls_verifies_certificate_and_host():
    args = connect_args({"DB_HOST": "h", "DB_PORT": 4000, "DB_USER": "u", "DB_PASSWORD": "p",
                         "DB_NAME": "d", "DB_SSL": True, "DB_SSL_CA": ""})
    ctx = args["ssl"]
    assert isinstance(ctx, ssl.SSLContext)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_db_ssl_flag_from_env(clean_env):
    clean_env.setenv("DB_SSL", "1")
    app = create_app({"SECRET_KEY": "dev", **NO_DB})
    assert app.config["DB_SSL"] is True


# ---------- gunicorn PORT ----------

def _load_gunicorn_conf():
    path = os.path.join(os.path.dirname(__file__), "..", "gunicorn.conf.py")
    spec = importlib.util.spec_from_file_location("gunicorn_conf_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gunicorn_uses_render_port(clean_env):
    clean_env.setenv("PORT", "10000")
    assert _load_gunicorn_conf().bind == "0.0.0.0:10000"


def test_gunicorn_defaults_to_5000(clean_env):
    assert _load_gunicorn_conf().bind == "0.0.0.0:5000"


# ---------- Schema setup ----------

def test_schema_init_is_idempotent(db_app):
    from app import db
    with db_app.app_context():
        db.init_db()
        db.init_db()
        slabs = db.query("SELECT COUNT(*) AS n FROM tariff_slabs", one=True)["n"]
    assert slabs >= 1
    assert db_app.extensions.get("schema_ready") is True


def test_app_starts_when_db_is_down(clean_env):
    app = create_app({"SECRET_KEY": "dev", "TESTING": True, "INIT_DB_ON_START": True,
                      "DB_HOST": "127.0.0.1", "DB_PORT": 1})
    assert not app.extensions.get("schema_ready")
    # ...and keeps answering (the retry happens quietly before requests).
    assert app.test_client().get("/healthz").status_code == 503
