"""Accounts, farm-level access control and device keys."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.security import login_throttle

from conftest import ADMIN, login


@pytest.fixture(autouse=True)
def _reset_throttle():
    login_throttle.failures.clear()
    yield
    login_throttle.failures.clear()


def _as(c: TestClient, token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _zone1(client) -> dict:
    return next(z for z in client.get("/api/zones").json() if z["name"].startswith("Zone 1"))


def _second_farm(client) -> dict:
    """A farm with one zone, sensor and valve, owned by nobody but the admin."""
    farm = client.post("/api/farms", json={"name": "Ferme B", "region": "Taroudant"}).json()
    gh = client.post("/api/greenhouses", json={"farm_id": farm["id"], "name": "Serre B"}).json()
    profile = client.get("/api/crop-profiles").json()[0]
    zone = client.post("/api/zones", json={
        "greenhouse_id": gh["id"], "name": "B1", "crop_profile_id": profile["id"], "planting_date": "2026-10-01",
        "emitter_count": 1000, "emitter_flow_lph": 2,
    }).json()
    client.post("/api/sensors", json={"key": "b1-moist", "device_id": "esp-b1", "greenhouse_id": gh["id"],
                                      "zone_id": zone["id"], "metric": "soil_moisture"})
    client.post("/api/actuators", json={"key": "b1-valve", "device_id": "esp-b1", "zone_id": zone["id"]})
    return {"farm": farm, "gh": gh, "zone": zone}


def _add_member(client, farm_id: int, email: str, role: str) -> str:
    r = client.post(f"/api/farms/{farm_id}/members", json={
        "email": email, "name": email.split("@")[0], "password": "member-password-1", "role": role,
    })
    assert r.status_code == 201, r.text
    return email


def test_login_and_profile(anon):
    assert anon.get("/api/overview").status_code == 401
    assert anon.post("/api/auth/login", json={"email": ADMIN[0], "password": "nope"}).status_code == 401
    assert anon.post("/api/auth/login", json={"email": "ghost@x.io", "password": "nope"}).status_code == 401
    token = login(anon, ADMIN[0].upper(), ADMIN[1])  # email is case-insensitive
    me = anon.get("/api/auth/me", headers=_as(anon, token)).json()
    assert me["is_admin"] and me["farms"][0]["role"] == "owner"
    assert anon.get("/api/auth/me", headers=_as(anon, token + "x")).status_code == 401

    r = anon.patch("/api/auth/me", json={"notify_channels": ["sms"]}, headers=_as(anon, token))
    assert r.status_code == 422  # no phone yet
    r = anon.patch("/api/auth/me", json={"phone": "+212612345678", "notify_channels": ["sms", "whatsapp"],
                                          "language": "ar"}, headers=_as(anon, token))
    assert r.json()["language"] == "ar" and r.json()["notify_channels"] == ["sms", "whatsapp"]
    assert anon.patch("/api/auth/me", json={"phone": "0612345678"}, headers=_as(anon, token)).status_code == 422


def test_login_throttle(anon):
    for _ in range(8):
        assert anon.post("/api/auth/login", json={"email": ADMIN[0], "password": "bad"}).status_code == 401
    assert anon.post("/api/auth/login", json={"email": ADMIN[0], "password": ADMIN[1]}).status_code == 429


def test_password_change_signs_out_other_sessions(anon):
    old = login(anon, *ADMIN)
    r = anon.post("/api/auth/password", json={"current_password": "wrong", "new_password": "a-new-password-2"},
                  headers=_as(anon, old))
    assert r.status_code == 400
    r = anon.post("/api/auth/password", json={"current_password": ADMIN[1], "new_password": "a-new-password-2"},
                  headers=_as(anon, old))
    new = r.json()["token"]
    assert anon.get("/api/auth/me", headers=_as(anon, old)).status_code == 401
    assert anon.get("/api/auth/me", headers=_as(anon, new)).status_code == 200
    anon.post("/api/auth/logout-all", headers=_as(anon, new))
    assert anon.get("/api/auth/me", headers=_as(anon, new)).status_code == 401


def test_roles_on_one_farm(client, anon):
    farm_id = client.get("/api/farms").json()[0]["id"]
    _add_member(client, farm_id, "viewer@test.local", "viewer")
    _add_member(client, farm_id, "manager@test.local", "manager")
    viewer = _as(anon, login(anon, "viewer@test.local", "member-password-1"))
    manager = _as(anon, login(anon, "manager@test.local", "member-password-1"))
    z = _zone1(client)

    # viewers read everything of their farm but change nothing
    assert len(anon.get("/api/overview", headers=viewer).json()["farms"]) == 1
    assert anon.get("/api/overview", headers=viewer).json()["farms"][0]["role"] == "viewer"
    assert anon.get(f"/api/zones/{z['id']}/summary", headers=viewer).status_code == 200
    assert anon.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5}, headers=viewer).status_code == 403
    assert anon.patch(f"/api/zones/{z['id']}", json={"automation_mode": "auto"}, headers=viewer).status_code == 403
    assert anon.post(f"/api/farms/{farm_id}/device-keys", json={"name": "x"}, headers=viewer).status_code == 403

    # managers operate, but do not manage the team
    ev = anon.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5}, headers=manager)
    assert ev.status_code == 200 and "manager@test.local" in ev.json()["note"]
    assert anon.post(f"/api/farms/{farm_id}/members", json={"email": "x@test.local", "role": "viewer"},
                     headers=manager).status_code == 403
    assert anon.post("/api/farms", json={"name": "Mine"}, headers=manager).status_code == 403  # admins only

    # owners manage the team; a farm always keeps one owner
    members = client.get(f"/api/farms/{farm_id}/members").json()
    assert {m["role"] for m in members} == {"owner", "manager", "viewer"}
    admin_id = client.get("/api/auth/me").json()["id"]
    assert client.patch(f"/api/farms/{farm_id}/members/{admin_id}", json={"role": "viewer"}).status_code == 409
    assert client.delete(f"/api/farms/{farm_id}/members/{admin_id}").status_code == 409
    viewer_id = next(m["user_id"] for m in members if m["role"] == "viewer")
    assert client.patch(f"/api/farms/{farm_id}/members/{viewer_id}", json={"role": "manager"}).json()["role"] == "manager"
    assert client.delete(f"/api/farms/{farm_id}/members/{viewer_id}").status_code == 204
    assert anon.get("/api/overview", headers=viewer).json()["farms"] == []


def test_farms_are_isolated(client, anon):
    b = _second_farm(client)
    _add_member(client, b["farm"]["id"], "owner-b@test.local", "owner")
    owner_b = _as(anon, login(anon, "owner-b@test.local", "member-password-1"))
    z1 = _zone1(client)

    farms = anon.get("/api/farms", headers=owner_b).json()
    assert [f["name"] for f in farms] == ["Ferme B"]
    assert [z["name"] for z in anon.get("/api/zones", headers=owner_b).json()] == ["B1"]
    assert anon.get(f"/api/zones/{z1['id']}", headers=owner_b).status_code == 404  # not even revealed
    assert anon.get(f"/api/zones/{z1['id']}/summary", headers=owner_b).status_code == 404
    assert anon.post(f"/api/zones/{z1['id']}/irrigate", json={"duration_min": 5}, headers=owner_b).status_code == 404
    assert anon.get(f"/api/timeseries?metric=soil_moisture&zone_id={z1['id']}", headers=owner_b).status_code == 404
    assert all(s["key"] == "b1-moist" for s in anon.get("/api/sensors", headers=owner_b).json())
    assert [a["key"] for a in anon.get("/api/actuators", headers=owner_b).json()] == ["b1-valve"]

    # an alert on farm A is invisible to farm B
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    client.post("/api/ingest", json={"readings": [
        {"sensor": "gh1-z1-flow", "value": 4.0, "time": (now - timedelta(minutes=m)).isoformat()} for m in (3, 2, 1)
    ]})
    assert any(a["kind"] == "leak" for a in client.get("/api/alerts").json())
    assert anon.get("/api/alerts", headers=owner_b).json() == []
    assert anon.get("/api/overview", headers=owner_b).json()["open_alerts"] == 0
    leak = next(a for a in client.get("/api/alerts").json() if a["kind"] == "leak")
    assert anon.post(f"/api/alerts/{leak['id']}/resolve", headers=owner_b).status_code == 404
    assert anon.get("/api/analytics/water?days=3", headers=owner_b).json()["rows"] == []


def test_device_keys(client, device, anon):
    # the seeded key belongs to the demo farm
    r = device.post("/api/ingest", json={"readings": [{"sensor": "gh1-z1-ec", "value": 2.0}]}).json()
    assert r["accepted"] == 1
    assert device.get("/api/farms").status_code == 403  # devices cannot browse the platform
    assert device.get("/api/devices/esp32-gh1-z1/commands").status_code == 200

    b = _second_farm(client)
    r = device.post("/api/ingest", json={"readings": [{"sensor": "b1-moist", "value": 25.0}]}).json()
    assert r["accepted"] == 0 and r["rejected"][0]["reason"] == "unknown sensor"
    assert device.post("/api/actuators/b1-valve/state", json={"state": "open"}).status_code == 404

    # a key made for farm B works for farm B only, and can be revoked
    created = client.post(f"/api/farms/{b['farm']['id']}/device-keys", json={"name": "Gateway B"}).json()
    assert created["key"].startswith("dk_") and created["prefix"] == created["key"][:10]
    assert "key" not in client.get(f"/api/farms/{b['farm']['id']}/device-keys").json()[0]
    key_b = _as(anon, created["key"])
    assert anon.post("/api/ingest", json={"readings": [{"sensor": "b1-moist", "value": 25.0}]},
                     headers=key_b).json()["accepted"] == 1
    assert anon.post("/api/ingest", json={"readings": [{"sensor": "gh1-z1-ec", "value": 2.0}]},
                     headers=key_b).json()["accepted"] == 0
    assert anon.get("/api/devices/esp32-gh1-z1/commands", headers=key_b).json() == []
    client.delete(f"/api/farms/{b['farm']['id']}/device-keys/{created['id']}")
    assert anon.post("/api/ingest", json={"readings": []}, headers=key_b).status_code == 401
    assert anon.post("/api/ingest", json={"readings": []}, headers=_as(anon, "dk_unknown")).status_code == 401


def test_state_report_cannot_close_another_zones_event(client, device):
    zones = sorted(client.get("/api/zones").json(), key=lambda z: z["id"])
    ev = client.post(f"/api/zones/{zones[1]['id']}/irrigate", json={"duration_min": 5}).json()
    # valve of zone 1 reports with the event id of zone 2: ignored
    device.post("/api/actuators/gh1-z1-valve/state", json={"state": "closed", "event_id": ev["id"]})
    assert client.get(f"/api/zones/{zones[1]['id']}/events").json()[0]["status"] == "requested"


def test_admin_user_management(client, anon):
    u = client.post("/api/users", json={"email": "agro@test.local", "name": "Agronome",
                                        "password": "agro-password-1"}).json()
    assert client.post("/api/users", json={"email": "agro@test.local", "name": "x",
                                           "password": "agro-password-1"}).status_code == 409
    token = login(anon, "agro@test.local", "agro-password-1")
    assert anon.get("/api/users", headers=_as(anon, token)).status_code == 403
    client.patch(f"/api/users/{u['id']}", json={"active": False})
    assert anon.get("/api/auth/me", headers=_as(anon, token)).status_code == 401
    assert anon.post("/api/auth/login", json={"email": "agro@test.local",
                                              "password": "agro-password-1"}).status_code == 401
    me = client.get("/api/auth/me").json()
    assert client.patch(f"/api/users/{me['id']}", json={"is_admin": False}).status_code == 409


def test_crud_of_the_hierarchy(client):
    b = _second_farm(client)
    assert client.patch(f"/api/farms/{b['farm']['id']}", json={"region": "Agadir"}).json()["region"] == "Agadir"
    assert client.patch(f"/api/greenhouses/{b['gh']['id']}", json={"water_ec_ds_m": 1.4}).json()["water_ec_ds_m"] == 1.4
    sensor = client.get(f"/api/sensors?zone_id={b['zone']['id']}").json()[0]
    assert client.patch(f"/api/sensors/{sensor['id']}", json={"active": False}).json()["active"] is False
    other_zone = _zone1(client)
    assert client.patch(f"/api/sensors/{sensor['id']}", json={"zone_id": other_zone["id"]}).status_code == 422
    assert client.delete(f"/api/zones/{b['zone']['id']}").status_code == 204
    assert client.delete(f"/api/farms/{b['farm']['id']}").status_code == 204
    assert client.get(f"/api/farms/{b['farm']['id']}").status_code == 404
