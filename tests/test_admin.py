"""Admin area: access control, user management and the tariff editor."""
import pymysql
import pytest

from app.usage import compute_bill, validate_tariff_rows
from conftest import _connect, csrf, login, new_email, register

ADMIN_GETS = ["/admin/", "/admin/users", "/admin/tariff"]


def _sql(db_config, sql, params=()):
    conn = _connect(db_config)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    conn.close()
    return rows


def _user_id(db_config, email):
    return _sql(db_config, "SELECT id FROM users WHERE email = %s", (email,))[0]["id"]


def _signed_in(app, db_config, admin=False):
    client = app.test_client()
    email = new_email()
    register(client, email)
    if admin:
        _sql(db_config, "UPDATE users SET role = 'admin' WHERE email = %s", (email,))
    login(client, email)
    client.email, client.user_id = email, _user_id(db_config, email)
    return client


@pytest.fixture
def admin(db_app, db_config):
    return _signed_in(db_app, db_config, admin=True)


@pytest.fixture
def user(db_app, db_config):
    return _signed_in(db_app, db_config)


@pytest.fixture
def restore_tariff(db_config):
    saved = _sql(db_config, "SELECT from_unit, to_unit, rate FROM tariff_slabs ORDER BY from_unit")
    yield
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM tariff_slabs")
        for s in saved:
            cur.execute("INSERT INTO tariff_slabs (from_unit, to_unit, rate) VALUES (%s, %s, %s)",
                        (s["from_unit"], s["to_unit"], s["rate"]))
    conn.close()


# ---------- Access control ----------

@pytest.mark.parametrize("path", ADMIN_GETS)
def test_non_admin_gets_403(user, path):
    assert user.get(path).status_code == 403


def test_non_admin_cannot_post_admin_actions(user, admin):
    token = csrf(user, "/readings/")
    for path, data in [(f"/admin/users/{admin.user_id}/admin", {"admin": "0"}),
                       (f"/admin/users/{admin.user_id}/active", {"active": "0"}),
                       ("/admin/tariff", {"to_unit": [""], "rate": ["1"]})]:
        assert user.post(path, data={"csrf_token": token, **data}).status_code == 403


@pytest.mark.parametrize("path", ADMIN_GETS)
def test_logged_out_redirects_to_login(db_client, path):
    resp = db_client.get(path)
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]


def test_admin_link_only_for_admins(user, admin):
    assert 'href="/admin/"' not in user.get("/dashboard").get_data(as_text=True)
    assert 'href="/admin/"' in admin.get("/dashboard").get_data(as_text=True)


def test_admin_pages_render(admin):
    overview = admin.get("/admin/").get_data(as_text=True)
    for label in ("Total users", "Total readings", "Total energy recorded", "Alerts fired today"):
        assert label in overview
    users = admin.get("/admin/users").get_data(as_text=True)
    assert admin.email in users and "(you)" in users


def test_admin_post_needs_csrf(admin, user):
    resp = admin.post(f"/admin/users/{user.user_id}/admin", data={"admin": "1"})
    assert resp.status_code == 400


# ---------- Users ----------

def test_make_and_remove_admin(admin, user, db_config):
    token = csrf(admin, "/admin/users")
    admin.post(f"/admin/users/{user.user_id}/admin", data={"csrf_token": token, "admin": "1"})
    assert _sql(db_config, "SELECT role FROM users WHERE id = %s", (user.user_id,))[0]["role"] == "admin"
    assert user.get("/admin/").status_code == 200
    admin.post(f"/admin/users/{user.user_id}/admin", data={"csrf_token": token, "admin": "0"})
    assert _sql(db_config, "SELECT role FROM users WHERE id = %s", (user.user_id,))[0]["role"] == "user"
    assert user.get("/admin/").status_code == 403


def test_admin_cannot_remove_own_admin(admin, db_config):
    token = csrf(admin, "/admin/users")
    resp = admin.post(f"/admin/users/{admin.user_id}/admin", data={"csrf_token": token, "admin": "0"})
    assert resp.status_code == 400
    assert "can&#39;t remove your own admin rights" in resp.get_data(as_text=True)
    assert _sql(db_config, "SELECT role FROM users WHERE id = %s", (admin.user_id,))[0]["role"] == "admin"


def test_admin_cannot_deactivate_self(admin, db_config):
    token = csrf(admin, "/admin/users")
    resp = admin.post(f"/admin/users/{admin.user_id}/active", data={"csrf_token": token, "active": "0"})
    assert resp.status_code == 400
    assert _sql(db_config, "SELECT is_active FROM users WHERE id = %s", (admin.user_id,))[0]["is_active"] == 1


def test_deactivate_logs_out_and_blocks_login(admin, user, db_app):
    token = csrf(admin, "/admin/users")
    admin.post(f"/admin/users/{user.user_id}/active", data={"csrf_token": token, "active": "0"})
    # Existing session is dropped at once...
    assert user.get("/dashboard").status_code == 302
    # ...and logging in again is refused.
    fresh = db_app.test_client()
    resp = login(fresh, user.email)
    assert resp.status_code == 403 and "deactivated" in resp.get_data(as_text=True)
    # Reactivate: login works again.
    admin.post(f"/admin/users/{user.user_id}/active", data={"csrf_token": token, "active": "1"})
    assert login(fresh, user.email).status_code == 302


def test_unknown_user_is_refused(admin):
    token = csrf(admin, "/admin/users")
    assert admin.post("/admin/users/999999999/active",
                      data={"csrf_token": token, "active": "0"}).status_code == 400


# ---------- Tariff (validation, no database) ----------

def test_tariff_rows_valid():
    slabs, errors = validate_tariff_rows([("100", "3"), ("200", "4.5"), ("", "6")])
    assert errors == []
    assert [(s["from_unit"], s["to_unit"]) for s in slabs] == [(0, 100), (100, 200), (200, None)]
    total, _ = compute_bill(250, slabs)
    assert total == 100 * 3 + 100 * 4.5 + 50 * 6


@pytest.mark.parametrize("rows, message", [
    ([("100", "0"), ("", "5")], "greater than 0"),
    ([("100", "-2"), ("", "5")], "greater than 0"),
    ([("100", "abc"), ("", "5")], "must be a number"),
    ([("200", "3"), ("100", "4"), ("", "5")], "upper limit (100) must be higher than the previous slab's (200)"),
    ([("100.00", "3"), ("50.50", "4"), ("", "5")], "upper limit (50.5) must be higher than the previous slab's (100)"),
    ([("100", "3"), ("100", "4"), ("", "5")], "higher than the previous"),
    ([("100", "3"), ("", "4"), ("300", "5")], "only the last slab"),
    ([("100", "3"), ("200", "4")], "Leave the last slab"),
    ([("0", "3"), ("", "4")], "greater than 0"),
    ([("x", "3"), ("", "4")], "must be a number"),
    ([("", ""), ("", "")], "at least one slab"),
    ([("", "5000")], "too high"),
])
def test_tariff_rows_invalid(rows, message):
    _, errors = validate_tariff_rows(rows)
    assert any(message in e for e in errors), errors


# ---------- Tariff page (database) ----------

def test_admin_tariff_save_changes_bills(admin, restore_tariff):
    token = csrf(admin, "/admin/tariff")
    resp = admin.post("/admin/tariff", data={"csrf_token": token, "to_unit": ["50", ""],
                                             "rate": ["2", "10"]}, follow_redirects=True)
    assert "Tariff saved" in resp.get_data(as_text=True)
    page = admin.get("/tariff/").get_data(as_text=True)
    assert "2.00" in page and "10.00" in page and "Above 50" in page


def test_admin_tariff_invalid_keeps_old_tariff(admin, db_config, restore_tariff):
    before = _sql(db_config, "SELECT from_unit, to_unit, rate FROM tariff_slabs ORDER BY from_unit")
    token = csrf(admin, "/admin/tariff")
    resp = admin.post("/admin/tariff", data={"csrf_token": token, "to_unit": ["100", "50", ""],
                                             "rate": ["3", "4", "0"]})
    assert resp.status_code == 400
    body = resp.get_data(as_text=True)
    assert "higher than the previous" in body and "greater than 0" in body
    assert _sql(db_config, "SELECT from_unit, to_unit, rate FROM tariff_slabs ORDER BY from_unit") == before
