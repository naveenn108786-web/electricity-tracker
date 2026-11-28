"""Step 7: scene catalog, scene start endpoint, source tagging and filters."""
import pymysql
import pytest

from app.scenes import PROFILES, SCENE_SOURCES, SCENES, SCHEDULES
from conftest import _connect, csrf, login, new_email, register


# ---------- Catalog (no database) ----------

def test_three_scenes_with_their_own_sources():
    assert set(SCENES) == {"house", "office", "factory"}
    assert {s["source"] for s in SCENES.values()} == {"3d", "3d-office", "3d-factory"}
    assert SCENE_SOURCES == {"3d", "3d-office", "3d-factory"}


def test_catalog_entries_are_valid():
    names = []
    for key, scene in SCENES.items():
        keys = [a["key"] for a in scene["appliances"]]
        assert len(keys) == len(set(keys)), key
        for a in scene["appliances"]:
            assert a["watts"] > 0 and a["name"] and a["room"]
            assert a["schedule"] in SCHEDULES
            assert a.get("profile") in PROFILES
            names.append(a["name"])
    # Appliance names are unique per user, so scenes must not share a name.
    assert len(names) == len(set(names))


def test_office_and_factory_have_the_requested_equipment():
    office = {a["name"] for a in SCENES["office"]["appliances"]}
    factory = {a["name"] for a in SCENES["factory"]["appliances"]}
    for word in ["Desk computers", "ceiling lights", "AC", "printer", "Server rack", "Coffee", "Lift"]:
        assert any(word.lower() in n.lower() for n in office), word
    for word in ["Lathe", "Conveyor", "CNC", "compressor", "Industrial lights", "Exhaust", "Forklift charger"]:
        assert any(word.lower() in n.lower() for n in factory), word


# ---------- Endpoints (database) ----------

@pytest.fixture
def api_client(db_client):
    email = new_email()
    register(db_client, email)
    login(db_client, email)
    db_client.token = csrf(db_client, "/dashboard")
    db_client.email = email
    return db_client


def start(client, scene, token=True):
    headers = {"X-CSRF-Token": client.token} if token else {}
    return client.post(f"/api/scenes/{scene}/start", headers=headers)


def user_appliances(db_config, email):
    conn = _connect(db_config)
    with conn.cursor(pymysql.cursors.DictCursor) as cur:
        cur.execute("""SELECT a.name, a.scene FROM appliances a JOIN users u ON u.id = a.user_id
                       WHERE u.email = %s ORDER BY a.name""", (email,))
        rows = cur.fetchall()
    conn.close()
    return rows


def test_list_scenes(api_client):
    body = api_client.get("/api/scenes").get_json()
    assert [s["key"] for s in body["scenes"]] == ["house", "office", "factory"]
    office = body["scenes"][1]
    assert office["source"] == "3d-office" and len(office["appliances"]) == 9


def test_scenes_require_login(db_client):
    assert db_client.get("/api/scenes").status_code == 401
    assert db_client.post("/api/scenes/office/start").status_code == 401


def test_start_requires_csrf(api_client):
    assert start(api_client, "office", token=False).status_code == 400


def test_unknown_scene(api_client):
    assert start(api_client, "spaceship").status_code == 404


def test_start_creates_tagged_appliances_once(api_client, db_config):
    first = start(api_client, "factory").get_json()
    assert first["created"] == 7 and first["source"] == "3d-factory"
    assert all(a["appliance_id"] for a in first["appliances"])

    second = start(api_client, "factory").get_json()
    assert second["created"] == 0
    assert [a["appliance_id"] for a in second["appliances"]] == [a["appliance_id"] for a in first["appliances"]]

    rows = user_appliances(db_config, api_client.email)
    assert len(rows) == 7 and {r["scene"] for r in rows} == {"factory"}


def test_start_reuses_existing_appliance_names(api_client, db_config):
    # "Refrigerator" already exists from a manual reading (no scene yet).
    api_client.post("/readings/new", data={"csrf_token": api_client.token, "date": "2026-11-01",
                                           "kwh": "1", "appliance": "Refrigerator"})
    body = start(api_client, "house").get_json()
    assert body["created"] == 8                       # 9 house appliances, 1 reused

    rows = user_appliances(db_config, api_client.email)
    names = [r["name"] for r in rows]
    assert names.count("Refrigerator") == 1
    assert {r["scene"] for r in rows} == {"house"}    # reused one got tagged too


def test_readings_tagged_by_scene_source(api_client):
    start(api_client, "office")
    resp = api_client.post("/api/readings", headers={"X-CSRF-Token": api_client.token}, json={
        "readings": [{"kwh": 0.4, "appliance": "Server rack", "source": "3d-office"},
                     {"kwh": 2.5, "appliance": "CNC machine", "source": "3d-factory"}]})
    assert resp.status_code == 201

    office = api_client.get("/readings/?source=3d-office").get_data(as_text=True)
    assert "Server rack" in office and "CNC machine" not in office
    factory = api_client.get("/readings/?source=3d-factory").get_data(as_text=True)
    assert "CNC machine" in factory and "Server rack" not in factory
    assert "2.500" in factory


def test_reading_for_new_scene_appliance_is_tagged(api_client, db_config):
    api_client.post("/api/readings", headers={"X-CSRF-Token": api_client.token},
                    json={"kwh": 1, "appliance": "Lathe", "source": "3d-factory"})
    rows = user_appliances(db_config, api_client.email)
    assert rows == [{"name": "Lathe", "scene": "factory"}]


def test_unknown_source_filter_shows_everything(api_client):
    api_client.post("/api/readings", headers={"X-CSRF-Token": api_client.token}, json={"kwh": 1})
    page = api_client.get("/readings/?source=bogus").get_data(as_text=True)
    assert "No readings" not in page


def test_schema_migrated(db_config):
    conn = _connect(db_config)
    with conn.cursor() as cur:
        cur.execute("""SELECT COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                       AND TABLE_NAME = 'readings' AND COLUMN_NAME = 'source'""")
        assert "3d-factory" in cur.fetchone()[0]
        cur.execute("""SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
                       AND TABLE_NAME = 'appliances' AND COLUMN_NAME = 'scene'""")
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT COUNT(*) FROM scene_appliances")
        assert cur.fetchone()[0] == sum(len(s["appliances"]) for s in SCENES.values())
    conn.close()
