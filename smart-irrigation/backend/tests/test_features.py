"""Crop cycles, device registry and calibration, emergency stop, feedback, SaaS limits, weather and analytics."""

from datetime import date, timedelta

from app.db import SessionLocal, utcnow
from app.models import Alert, AuditLog, Farm, Greenhouse, Measurement, Sensor, Subscription, WeatherDay, Zone
from app.mqtt import StatusMessage, parse_message
from app.services import engine, monitoring, weather

from conftest import login
from test_api import feed_climate, post_readings, zone1


def farm_id(client):
    return client.get("/api/farms").json()[0]["id"]


def test_crop_cycle_lifecycle_and_stage_override(client):
    z = zone1(client)
    cycles = client.get(f"/api/zones/{z['id']}/cycles").json()
    assert len(cycles) == 1 and cycles[0]["ended_on"] is None  # seeded with the zone

    profiles = {p["crop"]: p["id"] for p in client.get("/api/crop-profiles").json()}
    r = client.post(f"/api/zones/{z['id']}/cycles", json={"crop_profile_id": profiles["pepper"],
                                                           "planted_on": "2026-12-01"})
    assert r.status_code == 409  # one open cycle per zone

    closed = client.post(f"/api/cycles/{cycles[0]['id']}/close", json={"ended_on": "2026-12-10", "yield_kg": 8200})
    assert closed.status_code == 200 and closed.json()["yield_kg"] == 8200
    new = client.post(f"/api/zones/{z['id']}/cycles", json={
        "crop_profile_id": profiles["pepper"], "planted_on": "2026-12-12", "plant_count": 1800, "variety": "Lamuyo",
    })
    assert new.status_code == 201
    zone = client.get(f"/api/zones/{z['id']}").json()
    assert zone["crop_profile_id"] == profiles["pepper"] and zone["planting_date"] == "2026-12-12"
    assert zone["plant_count"] == 1800

    # Stage seen in the field replaces the calendar
    assert client.patch(f"/api/zones/{z['id']}", json={"stage_override": "mid_season"}).status_code == 200
    assert client.get(f"/api/zones/{z['id']}/summary").json()["stage"] == "mid_season"
    assert client.patch(f"/api/zones/{z['id']}", json={"stage_override": "flowering"}).status_code == 422
    assert client.patch(f"/api/zones/{z['id']}", json={"stage_override": None}).status_code == 200
    assert client.get(f"/api/zones/{z['id']}/summary").json()["stage"] == "initial"

    actions = [a["action"] for a in client.get(f"/api/farms/{farm_id(client)}/audit").json()]
    assert {"cycle.close", "cycle.open", "zone.update"} <= set(actions)


def test_device_heartbeat_registry_and_mqtt_status(client, device):
    msg = parse_message("oepp/esp32-gh1-z1/status", b'{"fw": "1.4.0", "rssi": -71, "supply_v": 12.2}')
    assert isinstance(msg, StatusMessage) and msg.device_id == "esp32-gh1-z1"

    r = device.post("/api/devices/esp32-gh1-z1/status", json={"fw": "1.4.0", "rssi": -71, "supply_v": 12.2,
                                                                 "uptime_s": 3600, "buffered": 0})
    assert r.status_code == 200 and r.json()["online"] is True
    assert device.post("/api/devices/unknown-device/status", json={}).status_code == 200  # registered on first contact
    assert client.post("/api/devices/esp32-gh1-z1/status", json={}).status_code == 200  # service-level admin

    devs = {d["device_id"]: d for d in client.get(f"/api/farms/{farm_id(client)}/devices").json()}
    z1 = devs["esp32-gh1-z1"]
    assert z1["online"] and z1["firmware_version"] == "1.4.0" and z1["rssi_dbm"] == -71
    assert z1["sensors"] == 6 and z1["actuators"] == 1
    assert not devs["esp32-gh1-z2"]["online"]
    assert "unknown-device" in devs

    # A last-will "offline" message marks it offline at once
    device.post("/api/devices/esp32-gh1-z1/status", json={"online": False})
    devs = {d["device_id"]: d for d in client.get(f"/api/farms/{farm_id(client)}/devices").json()}
    assert not devs["esp32-gh1-z1"]["online"]

    reg = client.post("/api/devices", json={"device_id": "gw-01", "farm_id": farm_id(client), "kind": "gateway"})
    assert reg.status_code == 201
    assert client.post("/api/devices", json={"device_id": "gw-01", "farm_id": farm_id(client)}).status_code == 409


def test_calibration_applies_to_new_readings_and_data_quality(client, seeded):
    sensors = {s["key"]: s for s in client.get("/api/sensors").json()}
    sid = sensors["gh1-z1-moist-a"]["id"]
    bad = client.post(f"/api/sensors/{sid}/calibrations", json={"method": "two_point",
                                                                 "points": [{"raw": 10, "reference": 12}]})
    assert bad.status_code == 422
    cal = client.post(f"/api/sensors/{sid}/calibrations", json={
        "method": "two_point", "points": [{"raw": 10, "reference": 12}, {"raw": 40, "reference": 36}],
        "notes": "gravimetric samples",
    })
    assert cal.status_code == 201
    assert abs(cal.json()["gain"] - 0.8) < 1e-6 and abs(cal.json()["offset"] - 4.0) < 1e-6

    post_readings(client, {"gh1-z1-moist-a": 25.0})
    with SessionLocal() as s:
        m = s.query(Measurement).filter(Measurement.sensor_id == sid).one()
        assert m.raw_value == 25.0 and abs(m.value - 24.0) < 1e-6

    # Rejected readings are counted per sensor
    post_readings(client, {"gh1-z1-pres": 99})
    dq = client.get(f"/api/farms/{farm_id(client)}/data-quality?hours=1").json()
    rows = {r["sensor"]: r for r in dq["sensors"]}
    assert rows["gh1-z1-moist-a"]["received"] == 1 and rows["gh1-z1-moist-a"]["calibrated"]
    assert rows["gh1-z1-pres"]["rejected"] == 1
    assert rows["gh1-z2-ec"]["received"] == 0 and rows["gh1-z2-ec"]["largest_gap_min"] >= 59
    assert 0 <= dq["overall_completeness_pct"] < 5

    reset = client.post(f"/api/sensors/{sid}/calibrations", json={"method": "reset"})
    assert reset.status_code == 201
    assert client.get("/api/sensors").json()[0] is not None
    assert len(client.get(f"/api/sensors/{sid}/calibrations").json()) == 2


def test_emergency_stop_blocks_irrigation_until_resume(client):
    z = zone1(client)
    fid = farm_id(client)
    started = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 10})
    assert started.status_code == 200

    stop = client.post(f"/api/farms/{fid}/emergency-stop")
    assert stop.status_code == 200 and stop.json()["valves_closed"] == 3
    assert client.get(f"/api/farms/{fid}").json()["paused_at"] is not None
    blocked = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 10}, headers={"Accept-Language": "en"})
    assert blocked.status_code == 409 and "emergency stop" in blocked.json()["detail"]

    # The worker cycle leaves paused farms alone (no automatic or scheduled start)
    with SessionLocal() as s:
        zone = s.get(Zone, z["id"])
        zone.automation_mode = "auto"
        s.commit()
        engine.run_cycle(s)
        s.commit()

    assert client.post(f"/api/farms/{fid}/resume").status_code == 200
    assert client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5}).status_code == 200
    actions = {a["action"] for a in client.get(f"/api/farms/{fid}/audit").json()}
    assert {"farm.emergency_stop", "farm.resume", "irrigation.manual"} <= actions


def test_viewer_cannot_stop_farm_or_read_audit(client, anon):
    fid = farm_id(client)
    client.post(f"/api/farms/{fid}/members", json={"email": "viewer@test.local", "role": "viewer", "name": "V",
                                                    "password": "viewer-password-1"})
    anon.headers["Authorization"] = f"Bearer {login(anon, 'viewer@test.local', 'viewer-password-1')}"
    assert anon.post(f"/api/farms/{fid}/emergency-stop").status_code == 403
    assert anon.get(f"/api/farms/{fid}/audit").status_code == 403
    assert anon.get(f"/api/farms/{fid}/devices").status_code == 200
    assert anon.get("/api/organizations").json() == []


def test_reject_with_reason_and_history(client):
    z = zone1(client)
    feed_climate(client)
    post_readings(client, {"gh1-z1-moist-a": 23.5, "gh1-z1-moist-b": 24.5}, minutes_ago=2)
    rec = client.post(f"/api/zones/{z['id']}/recommendations").json()
    r = client.post(f"/api/recommendations/{rec['id']}/reject",
                    json={"reason": "already_irrigated", "feedback": "Arrosé à la main ce matin"})
    assert r.status_code == 200
    assert r.json()["rejection_reason"] == "already_irrigated" and r.json()["feedback"]
    assert client.post(f"/api/recommendations/{rec['id']}/reject", json={"reason": "bogus"}).status_code == 422

    rec2 = client.post(f"/api/zones/{z['id']}/recommendations").json()
    ok = client.post(f"/api/recommendations/{rec2['id']}/approve",
                     json={"duration_min": max(1, round(rec2["duration_min"] / 2)), "reason": "too_much"})
    assert ok.status_code == 200
    hist = client.get(f"/api/zones/{z['id']}/recommendation-history").json()
    assert hist["by_status"]["rejected"] == 1 and hist["acceptance_pct"] == 50.0
    assert hist["adjusted"] == 1 and hist["rejection_reasons"] == {"already_irrigated": 1}


def test_plan_zone_limit(client, seeded):
    gh = client.get("/api/greenhouses").json()[0]
    with SessionLocal() as s:
        sub = s.query(Subscription).one()
        sub.plan.max_zones = 3
        s.commit()
    r = client.post("/api/zones", json={"greenhouse_id": gh["id"], "name": "Zone 4"}, headers={"Accept-Language": "en"})
    assert r.status_code == 402 and "allows 3 zones" in r.json()["detail"]
    with SessionLocal() as s:
        s.query(Subscription).one().plan.max_zones = 4
        s.commit()
    assert client.post("/api/zones", json={"greenhouse_id": gh["id"], "name": "Zone 4"}).status_code == 201

    org = client.get("/api/organizations").json()[0]
    usage = client.get(f"/api/organizations/{org['id']}/usage").json()
    assert usage["zones"] == 4 and usage["max_zones"] == 4 and usage["plan"] == "Pilote"
    subs = client.get(f"/api/organizations/{org['id']}/subscriptions").json()
    assert subs[0]["plan"]["code"] == "pilot"


def fake_weather(lat, lon):
    today = utcnow().date()
    return [{"day": today + timedelta(days=i), "et0_mm": 4.0 + i * 0.5, "t_max_c": 22 + i, "t_min_c": 9,
             "radiation_mj_m2": 15, "precipitation_mm": 0} for i in range(-2, 4)]


def test_weather_fallback_and_forecast(client):
    fid = farm_id(client)
    z = zone1(client)
    with SessionLocal() as s:
        stats = weather.refresh_all(s, fetcher=fake_weather)
        s.commit()
    assert stats == {"farms": 1, "days": 6, "errors": 0}
    w = client.get(f"/api/farms/{fid}/weather").json()
    assert len(w["days"]) == 6 and sum(d["is_forecast"] for d in w["days"]) == 3

    # No greenhouse climate sensor data: ET0 comes from outside weather × greenhouse factor
    post_readings(client, {"gh1-z1-moist-a": 25.0, "gh1-z1-moist-b": 25.0}, minutes_ago=1)
    rec = client.post(f"/api/zones/{z['id']}/recommendations", headers={"Accept-Language": "en"}).json()
    assert abs(rec["details"]["et0_mm"] - 4.0 * 0.7) < 0.01
    assert any("outside weather" in w for w in rec["details"]["warnings"])
    assert rec["confidence"] == "medium"

    fc = client.get(f"/api/zones/{z['id']}/forecast").json()
    assert fc["method"] == "weather_forecast" and fc["kind"] == "estimated" and len(fc["days"]) == 3
    assert fc["days"][1]["requirement_l"] > fc["days"][0]["requirement_l"]  # ET0 rises in the fake forecast
    assert "confidence_medium" in fc["limitations"]


def test_forecast_without_weather_says_so(client):
    z = zone1(client)
    feed_climate(client)
    post_readings(client, {"gh1-z1-moist-a": 25.0}, minutes_ago=1)
    client.post(f"/api/zones/{z['id']}/recommendations")
    fc = client.get(f"/api/zones/{z['id']}/forecast").json()
    assert fc["method"] == "recent_requirement" and "no_weather_forecast" in fc["limitations"]


def test_climate_band_and_soil_moisture_alerts(client, seeded):
    gh_id = client.get("/api/greenhouses").json()[0]["id"]
    post_readings(client, {"gh1-air-t": 38.0}, minutes_ago=12, step_min=5, count=3)
    with SessionLocal() as s:
        gh = s.get(Greenhouse, gh_id)
        assert [f.kind for f in monitoring.check_climate(s, gh)] == ["air_temperature_high"]
        # No band, no alert: thresholds are never invented
        gh.air_temp_max_c = None
        gh.air_temp_min_c = None
        assert monitoring.check_climate(s, gh) == []
        s.commit()
        assert s.query(Alert).filter(Alert.kind == "air_temperature_high").one().resolved_at is not None

    z = zone1(client)
    post_readings(client, {"gh1-z1-moist-a": 15.0, "gh1-z1-moist-b": 16.0}, minutes_ago=12, step_min=5, count=3)
    with SessionLocal() as s:
        zone = s.get(Zone, z["id"])
        assert [f.kind for f in monitoring.check_soil_moisture(s, zone)] == ["soil_moisture_low"]
        s.commit()
    alerts = client.get("/api/alerts", headers={"Accept-Language": "fr"}).json()
    low = next(a for a in alerts if a["kind"] == "soil_moisture_low")
    assert low["severity"] == "critical" and "%" in low["message"]


def test_irrigation_done_notification(client, seeded):
    z = zone1(client)
    client.patch("/api/auth/me", json={"phone": "+212600000001", "notify_channels": ["sms"],
                                       "notify_irrigation_done": True})
    ev = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5}).json()
    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "open", "event_id": ev["id"]})
    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "closed", "event_id": ev["id"], "volume_l": 300})
    notes = client.get("/api/auth/notifications").json()
    assert any(n["topic"] == f"irrigation:{ev['id']}" for n in notes)


def test_dashboards(client):
    fid = farm_id(client)
    gh_id = client.get("/api/greenhouses").json()[0]["id"]
    post_readings(client, {"gh1-air-t": 24.0, "gh1-z1-moist-a": 26.0})
    g = client.get(f"/api/greenhouses/{gh_id}/summary").json()
    assert g["air_temp_band"] == {"min_c": 10.0, "max_c": 35.0} and len(g["zones"]) == 3
    sensors = {s["key"]: s for s in g["sensors"]}
    assert not sensors["gh1-air-t"]["stale"] and sensors["gh1-z2-ec"]["stale"]

    farm = client.get("/api/overview").json()["farms"][0]
    assert farm["devices"]["total"] == 4 and farm["water_source"] == "well" and farm["paused_at"] is None

    a = client.get(f"/api/farms/{fid}/analytics?days=7").json()
    assert len(a["zones"]) == 3 and len(a["water"]["days"]) == 7
    assert {"l_per_m2_day", "l_per_plant_day", "mean_interval_h"} <= set(a["zones"][0])


def test_add_missing_columns_is_idempotent(seeded):
    from app.db import add_missing_columns, engine as db_engine

    assert add_missing_columns(db_engine) == []
    with SessionLocal() as s:
        assert s.query(Farm).one().organization_id is not None
        assert s.query(WeatherDay).count() == 0
        assert s.query(Sensor).count() > 0
        assert s.query(AuditLog).count() == 0
    assert date.today()  # keep the import used
