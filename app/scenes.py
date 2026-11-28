"""Catalog of 3D simulator scenes and their appliances.

This is the single source of truth: the 3D page loads it from
GET /api/scenes, and it is copied into the scenes / scene_appliances
tables on startup (see sync_catalog) so Grafana can use it too.

schedule  - what "Auto" mode does with the appliance as the clock moves:
    manual   never switched automatically
    always   on all the time (server rack, fridge)
    dark     on from dusk (18:00) to dawn (06:30)
    office   on during office hours, 09:00-18:00
    shift    on during factory shifts, 06:00-22:00 (A: 6-14, B: 14-22)
    shift_lights  on during shifts, and whenever it's dark
    night    on outside shifts, 22:00-06:00 (forklift charging)
profile   - how the power draw changes with the hour (see house.js / main.js)
    ac (more in afternoon heat), fridge, duty (cycles on and off)
"""

SCENES = {
    "house": {
        "name": "House",
        "source": "3d",
        "appliances": [
            {"key": "ac", "name": "Air conditioner", "room": "Bedroom", "watts": 1500, "schedule": "manual", "profile": "ac"},
            {"key": "bedlight", "name": "Bedroom light", "room": "Bedroom", "watts": 40, "schedule": "dark"},
            {"key": "tv", "name": "TV", "room": "Living room", "watts": 100, "schedule": "manual"},
            {"key": "fan", "name": "Fan", "room": "Living room", "watts": 75, "schedule": "manual"},
            {"key": "lights", "name": "Lights", "room": "Living room", "watts": 60, "schedule": "dark"},
            {"key": "fridge", "name": "Refrigerator", "room": "Kitchen", "watts": 150, "schedule": "always", "profile": "fridge"},
            {"key": "microwave", "name": "Microwave", "room": "Kitchen", "watts": 1200, "schedule": "manual"},
            {"key": "geyser", "name": "Geyser", "room": "Bathroom", "watts": 2000, "schedule": "manual"},
            {"key": "washer", "name": "Washing machine", "room": "Utility", "watts": 500, "schedule": "manual"},
        ],
    },
    "office": {
        "name": "Office",
        "source": "3d-office",
        "appliances": [
            {"key": "pcs_a", "name": "Desk computers (row A)", "room": "Open office", "watts": 600, "schedule": "office"},
            {"key": "pcs_b", "name": "Desk computers (row B)", "room": "Open office", "watts": 600, "schedule": "office"},
            {"key": "ceiling", "name": "Office ceiling lights", "room": "Open office", "watts": 480, "schedule": "office"},
            {"key": "ac1", "name": "Office AC unit 1", "room": "Open office", "watts": 2000, "schedule": "office", "profile": "ac"},
            {"key": "ac2", "name": "Office AC unit 2", "room": "Open office", "watts": 2000, "schedule": "office", "profile": "ac"},
            {"key": "printer", "name": "Laser printer", "room": "Print corner", "watts": 600, "schedule": "office", "profile": "duty"},
            {"key": "server", "name": "Server rack", "room": "Server room", "watts": 1500, "schedule": "always"},
            {"key": "coffee", "name": "Coffee machine", "room": "Pantry", "watts": 1200, "schedule": "office", "profile": "duty"},
            {"key": "lift", "name": "Lift", "room": "Lobby", "watts": 3700, "schedule": "office", "profile": "duty"},
        ],
    },
    "factory": {
        "name": "Factory",
        "source": "3d-factory",
        "appliances": [
            {"key": "lathe", "name": "Lathe", "room": "Machine shop", "watts": 7500, "schedule": "shift"},
            {"key": "cnc", "name": "CNC machine", "room": "Machine shop", "watts": 11000, "schedule": "shift"},
            {"key": "conveyor", "name": "Conveyor belt", "room": "Assembly line", "watts": 2200, "schedule": "shift"},
            {"key": "compressor", "name": "Air compressor", "room": "Plant room", "watts": 15000, "schedule": "shift", "profile": "duty"},
            {"key": "highbay", "name": "Industrial lights", "room": "Shop floor", "watts": 4000, "schedule": "shift_lights"},
            {"key": "exhaust", "name": "Exhaust fans", "room": "Shop floor", "watts": 3000, "schedule": "shift"},
            {"key": "charger", "name": "Forklift charger", "room": "Loading bay", "watts": 6000, "schedule": "night"},
        ],
    },
}

SCHEDULES = {"manual", "always", "dark", "office", "shift", "shift_lights", "night"}
PROFILES = {None, "ac", "fridge", "duty"}
SCENE_SOURCES = {s["source"] for s in SCENES.values()}


def public_catalog():
    """Scenes as JSON-friendly dicts (key added, profile defaulted)."""
    out = []
    for key, scene in SCENES.items():
        out.append({
            "key": key, "name": scene["name"], "source": scene["source"],
            "appliances": [{"profile": None, **a} for a in scene["appliances"]],
        })
    return out


def sync_catalog(cur):
    """Copy the catalog into scenes / scene_appliances (plain tuple cursor)."""
    for key, scene in SCENES.items():
        cur.execute("""INSERT INTO scenes (scene_key, name, type, source) VALUES (%s, %s, %s, %s)
                       ON DUPLICATE KEY UPDATE name = VALUES(name), source = VALUES(source)""",
                    (key, scene["name"], key, scene["source"]))
    cur.execute("SELECT scene_key, id FROM scenes")
    ids = dict(cur.fetchall())
    for key, scene in SCENES.items():
        for a in scene["appliances"]:
            cur.execute("""INSERT INTO scene_appliances (scene_id, appliance_key, name, room, watts)
                           VALUES (%s, %s, %s, %s, %s)
                           ON DUPLICATE KEY UPDATE name = VALUES(name), room = VALUES(room),
                                                   watts = VALUES(watts)""",
                        (ids[key], a["key"], a["name"], a["room"], a["watts"]))
