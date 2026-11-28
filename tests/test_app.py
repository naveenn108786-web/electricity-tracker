"""Route tests that don't need a database."""


def test_index_redirects_to_login(client):
    resp = client.get("/")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_readings_require_login(client):
    for path in ["/readings/", "/readings/new", "/simulator/", "/dashboard"]:
        resp = client.get(path)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_login_page_renders(client):
    resp = client.get("/login")
    assert resp.status_code == 200
    assert b"Log in" in resp.data


def test_post_without_csrf_token_is_rejected(client):
    resp = client.post("/login", data={"email": "a@b.com", "password": "x"})
    assert resp.status_code == 400


def test_health_reports_unreachable_database(client):
    resp = client.get("/health")
    assert resp.status_code == 503
    assert resp.get_json()["database"] == "unreachable"


def test_api_summary_requires_login(client):
    assert client.get("/api/summary").status_code == 401
