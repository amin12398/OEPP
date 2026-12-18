from datetime import timedelta

from app.db import utcnow


def zone1(client):
    return next(z for z in client.get("/api/zones").json() if z["name"].startswith("Zone 1"))


def post_readings(client, values: dict, minutes_ago: float = 0, step_min: float = 0, count: int = 1):
    now = utcnow()
    readings = []
    for i in range(count):
        t = now - timedelta(minutes=minutes_ago - i * step_min)
        readings += [{"sensor": k, "value": v, "time": t.isoformat()} for k, v in values.items()]
    r = client.post("/api/ingest", json={"readings": readings})
    assert r.status_code == 200, r.text
    return r.json()


def feed_climate(client):
    # 24 hours of greenhouse climate: cool night, warm day
    for h in range(24):
        temp = 12 + 16 * max(0, 1 - abs(h - 13) / 7)
        post_readings(client, {"gh1-air-t": temp, "gh1-air-rh": 85 - 2 * (temp - 12)}, minutes_ago=(24 - h) * 60)


def test_health_and_hierarchy(client):
    assert client.get("/api/health").json()["status"] == "ok"
    farms = client.get("/api/farms").json()
    assert len(farms) == 1
    assert len(client.get("/api/zones").json()) == 3
    assert {p["crop"] for p in client.get("/api/crop-profiles").json()} == {"tomato", "cucumber", "pepper", "strawberry"}


def test_ingest_validation(client):
    res = post_readings(client, {"gh1-z1-moist-a": 27.0, "gh1-z1-pres": 99, "nope": 1})
    assert res["accepted"] == 1
    reasons = {r["sensor"]: r["reason"] for r in res["rejected"]}
    assert "outside plausible range" in reasons["gh1-z1-pres"]
    assert reasons["nope"] == "unknown sensor"
    # same timestamp again → duplicate, not double counted
    t = utcnow().isoformat()
    client.post("/api/ingest", json={"readings": [{"sensor": "gh1-z1-ec", "value": 2.0, "time": t}]})
    again = client.post("/api/ingest", json={"readings": [{"sensor": "gh1-z1-ec", "value": 2.0, "time": t}]}).json()
    assert again["duplicates"] == 1


def test_recommendation_approval_and_irrigation_lifecycle(client):
    z = zone1(client)
    feed_climate(client)
    post_readings(client, {"gh1-z1-moist-a": 23.5, "gh1-z1-moist-b": 24.5, "gh1-z1-ec": 2.0}, minutes_ago=2)

    rec = client.post(f"/api/zones/{z['id']}/recommendations").json()
    assert rec["should_irrigate"] and rec["status"] == "pending"
    assert rec["details"]["depletion_mm"] > 0 and rec["details"]["reasons"]
    assert rec["confidence"] == "high"

    # A newer computation supersedes the pending one
    rec2 = client.post(f"/api/zones/{z['id']}/recommendations").json()
    old = client.post(f"/api/recommendations/{rec['id']}/approve", json={}).status_code
    assert old == 409

    event = client.post(f"/api/recommendations/{rec2['id']}/approve", json={"decided_by": "Ahmed"}).json()
    assert event["status"] == "requested" and event["source"] == "recommendation"
    assert event["moisture_before"] == 24.0

    # cannot start a second irrigation on the same zone
    assert client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 10}).status_code == 409

    # controller polls the command over HTTP
    cmds = client.get("/api/devices/esp32-gh1-z1/commands").json()
    assert cmds == [{"actuator": "gh1-z1-valve", "action": "open",
                     "duration_s": round(rec2["duration_min"] * 60), "event_id": event["id"],
                     "command_id": cmds[0]["command_id"]}]
    assert client.get("/api/devices/esp32-gh1-z1/commands").json() == []  # delivered once

    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "open", "event_id": event["id"]})
    summary = client.get(f"/api/zones/{z['id']}/summary").json()
    assert summary["valve_state"] == "open" and summary["active_event"]["status"] == "running"

    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "closed", "event_id": event["id"], "volume_l": 3100})
    events = client.get(f"/api/zones/{z['id']}/events").json()
    assert events[0]["status"] == "completed" and events[0]["actual_volume_l"] == 3100

    water = client.get("/api/analytics/water?days=1").json()
    row = next(r for r in water["rows"] if r["zone_id"] == z["id"])
    assert row["applied_l"] == 3100 and row["irrigations"] == 1 and row["required_l"] > 0


def test_manual_irrigation_and_stop(client):
    z = zone1(client)
    ev = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 15}).json()
    assert ev["planned_volume_l"] == 1100  # 2200 emitters × 2 L/h × 0.25 h
    stop = client.post(f"/api/zones/{z['id']}/stop").json()
    assert stop["event_id"] == ev["id"]
    assert client.get(f"/api/zones/{z['id']}/events").json()[0]["status"] == "cancelled"
    assert client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 500}).status_code == 422


def test_leak_alert_from_ingested_flow(client):
    z = zone1(client)
    post_readings(client, {"gh1-z1-flow": 4.0, "gh1-z1-pres": 1.2}, minutes_ago=4, step_min=1, count=4)
    alerts = client.get("/api/alerts").json()
    leak = [a for a in alerts if a["kind"] == "leak"]
    assert len(leak) == 1 and leak[0]["zone_id"] == z["id"] and leak[0]["severity"] == "critical"

    # more readings refresh the same alert instead of creating duplicates
    post_readings(client, {"gh1-z1-flow": 4.2}, minutes_ago=0)
    assert len([a for a in client.get("/api/alerts").json() if a["kind"] == "leak"]) == 1

    a = client.post(f"/api/alerts/{leak[0]['id']}/acknowledge").json()
    assert a["acknowledged_at"]
    client.post(f"/api/alerts/{leak[0]['id']}/resolve")
    assert not [x for x in client.get("/api/alerts").json() if x["kind"] == "leak"]
    assert client.get("/api/overview").json()["open_alerts"] == 0


def test_safety_stop_on_burst_pipe(client, seeded):
    z = zone1(client)
    ev = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 30}).json()
    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "open", "event_id": ev["id"]})
    # pretend the valve opened 5 minutes ago so the settling window is over
    from app.models import Actuator

    valve = seeded.query(Actuator).filter_by(key="gh1-z1-valve").one()
    valve.state_changed_at = utcnow() - timedelta(minutes=5)
    seeded.commit()
    post_readings(client, {"gh1-z1-flow": 130.0, "gh1-z1-pres": 1.4}, minutes_ago=3, step_min=1, count=3)
    alert = next(a for a in client.get("/api/alerts").json() if a["kind"] == "high_flow")
    assert alert["details"].get("safety_stop") is True
    cmds = client.get("/api/devices/esp32-gh1-z1/commands").json()
    assert cmds[-1]["action"] == "close"


def test_overview_and_timeseries(client):
    z = zone1(client)
    post_readings(client, {"gh1-z1-moist-a": 26.0, "gh1-z1-moist-b": 28.0, "gh1-air-t": 22.0}, minutes_ago=30,
                  step_min=5, count=6)
    ov = client.get("/api/overview").json()
    gh = ov["farms"][0]["greenhouses"][0]
    card = next(c for c in gh["zones"] if c["id"] == z["id"])
    assert card["latest"]["soil_moisture"] == 27.0
    assert card["stage"] and card["crop"] == "tomato"
    assert gh["latest"]["air_temperature"] == 22.0
    ts = client.get(f"/api/timeseries?metric=soil_moisture&zone_id={z['id']}&hours=2&bucket_min=60").json()
    assert ts and all(p["min"] <= p["v"] <= p["max"] for p in ts)
    assert client.get("/api/timeseries?metric=soil_moisture").status_code == 422


def test_zone_update_validation(client):
    z = zone1(client)
    assert client.patch(f"/api/zones/{z['id']}", json={"automation_mode": "auto"}).json()["automation_mode"] == "auto"
    assert client.patch(f"/api/zones/{z['id']}", json={"wilting_point": 0.5}).status_code == 422


def test_engine_cycle_auto_mode(client, seeded):
    from app.services import engine

    z = zone1(client)
    client.patch(f"/api/zones/{z['id']}", json={"automation_mode": "auto"})
    feed_climate(client)
    post_readings(client, {"gh1-z1-moist-a": 23.0, "gh1-z1-moist-b": 23.0}, minutes_ago=1)
    stats = engine.run_cycle(seeded)
    seeded.commit()
    assert stats["recommendations"] == 3
    events = client.get(f"/api/zones/{z['id']}/events").json()
    assert events and events[0]["source"] == "auto"
    # other zones (approval/manual) are not irrigated automatically
    others = [x for x in client.get("/api/zones").json() if x["id"] != z["id"]]
    assert all(client.get(f"/api/zones/{o['id']}/events").json() == [] for o in others)


def test_service_token(anon, monkeypatch):
    from app import config
    from app.api import deps

    monkeypatch.setattr(deps, "settings", config.Settings(api_token="s3cret"))
    assert anon.get("/api/farms").status_code == 401
    assert anon.post("/api/farms", json={"name": "X"}, headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = anon.post("/api/farms", json={"name": "X"}, headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 201
