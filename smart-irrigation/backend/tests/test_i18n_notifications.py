"""French / Arabic messages, SMS-WhatsApp notifications and CSV exports."""

from __future__ import annotations

import re
import string
from datetime import datetime, timedelta, timezone

import pytest

from app import i18n
from app.intelligence.anomalies import Finding
from app.models import Notification, Recommendation, User, Zone
from app.services import alerts, notifications
from app.services.notifications import ConsoleProvider, SendError


def _fields(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}


def test_every_template_exists_in_every_language_with_the_same_fields():
    for code, templates in i18n.T.items():
        assert set(templates) == set(i18n.LANGUAGES), code
        assert _fields(templates["fr"]) == _fields(templates["en"]) == _fields(templates["ar"]), code


def test_pick_language():
    assert i18n.pick_language("ar-MA,ar;q=0.9,fr;q=0.8") == "ar"
    assert i18n.pick_language("de-DE,fr;q=0.5") == "fr"
    assert i18n.pick_language(None, "en") == "en"
    assert i18n.pick_language("xx", "zz") == "fr"


def test_rendering_with_decimal_comma_and_fallback():
    msg = {"code": "crop_stage", "params": {"stage": "mid_season", "day": 80, "kc": 1.15, "etc": 3.456}}
    assert i18n.render(msg, "fr") == "Stade pleine production (jour 80), Kc 1,15 → ETc 3,46 mm/jour."
    assert "منتصف الموسم" in i18n.render(msg, "ar")
    assert i18n.render(msg, "en").startswith("Crop stage mid-season (day 80), Kc 1.15")
    # unknown code or missing parameter → stored English text
    assert i18n.render({"code": "nope", "text": "fallback"}, "fr") == "fallback"
    assert i18n.render({"code": "crop_stage", "params": {}}, "fr", fallback="old text") == "old text"
    nested = {"code": "auto_failed", "params": {"error": {"code": "no_valve", "params": {"zone": "Z1"}}}}
    assert i18n.render(nested, "fr") == "Mode automatique : La zone « Z1 » n’a pas de vanne configurée."


def _zone1(client) -> dict:
    return next(z for z in client.get("/api/zones").json() if z["name"].startswith("Zone 1"))


def _dry_zone(client, zone_id: int) -> None:
    now = datetime.now(timezone.utc)
    readings = []
    for m in range(0, 60, 10):
        t = (now - timedelta(minutes=m)).isoformat()
        readings += [{"sensor": "gh1-z1-moist-a", "value": 21.0, "time": t},
                     {"sensor": "gh1-z1-moist-b", "value": 21.0, "time": t}]
    for h in range(0, 24, 2):
        t = (now - timedelta(hours=h)).isoformat()
        readings += [{"sensor": "gh1-air-t", "value": 18 + h % 12, "time": t},
                     {"sensor": "gh1-air-rh", "value": 70, "time": t}]
    assert client.post("/api/ingest", json={"readings": readings}).json()["accepted"] == len(readings)


def test_recommendation_reasons_follow_the_reader_language(client):
    z = _zone1(client)
    _dry_zone(client, z["id"])
    en = client.post(f"/api/zones/{z['id']}/recommendations", headers={"Accept-Language": "en"}).json()
    assert en["details"]["reasons"][0].startswith("Greenhouse air")
    assert len(en["details"]["reason_codes"]) == len(en["details"]["reasons"])
    fr = client.get(f"/api/zones/{z['id']}/recommendations", headers={"Accept-Language": "fr"}).json()[0]
    assert fr["details"]["reasons"][0].startswith("Air de la serre")
    ar = client.get(f"/api/zones/{z['id']}/summary", headers={"Accept-Language": "ar"}).json()
    assert "البيت المحمي" in ar["recommendation_detail"]["details"]["reasons"][0]
    # every reason has a template: nothing falls back to English in Arabic
    assert all(re.search(r"[\u0600-\u06FF]", r) for r in ar["recommendation_detail"]["details"]["reasons"])


def test_alert_messages_and_errors_are_translated(client):
    z = _zone1(client)
    now = datetime.now(timezone.utc)
    client.post("/api/ingest", json={"readings": [
        {"sensor": "gh1-z1-flow", "value": 4.0, "time": (now - timedelta(minutes=m)).isoformat()} for m in (3, 2, 1)
    ]})
    fr = next(a for a in client.get("/api/alerts", headers={"Accept-Language": "fr"}).json() if a["kind"] == "leak")
    assert fr["message"].startswith("De l’eau circule (4,0 L/min)")
    ar = next(a for a in client.get("/api/alerts", headers={"Accept-Language": "ar"}).json() if a["kind"] == "leak")
    assert "تسرب" in ar["message"]
    client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5})
    r = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 5}, headers={"Accept-Language": "fr"})
    assert r.status_code == 409 and r.json()["detail"] == "La zone « Zone 1 – Nord » est déjà en cours d’irrigation."


# ---- notifications ---------------------------------------------------------

@pytest.fixture()
def farmer(seeded):
    """The admin, as owner of the demo farm, set up to receive SMS + WhatsApp from warning level, in Arabic."""
    user = seeded.query(User).filter_by(email="admin@test.local").one()
    user.phone = "+212612345678"
    user.notify_channels = ["sms", "whatsapp"]
    user.notify_min_severity = "warning"
    user.notify_approvals = True
    user.language = "ar"
    seeded.commit()
    return user


def _leak(session, zone: Zone, severity: str = "critical"):
    return alerts.raise_alert(
        session, Finding("leak", severity, "Water is flowing", {"flow_lpm": 3.2}),
        greenhouse_id=zone.greenhouse_id, zone_id=zone.id,
    )


def test_alert_notifications_are_queued_then_sent(seeded, farmer):
    zone = seeded.query(Zone).first()
    alert = _leak(seeded, zone)
    queued = seeded.query(Notification).filter_by(alert_id=alert.id).all()
    assert {n.channel for n in queued} == {"sms", "whatsapp"} and all(n.status == "pending" for n in queued)
    assert "حرج" in queued[0].body and "3,2" in queued[0].body and "/alerts" in queued[0].body

    _leak(seeded, zone)  # same alert seen again: no new message
    assert seeded.query(Notification).filter_by(alert_id=alert.id).count() == 2

    stats = notifications.dispatch_pending(seeded)
    assert stats["sent"] == 2
    sms = notifications.provider_for("sms")
    assert isinstance(sms, ConsoleProvider) and sms.sent[0][1] == "+212612345678"
    assert all(n.status == "sent" and n.sent_at for n in seeded.query(Notification).all())


def test_severity_threshold_and_escalation(seeded, farmer):
    zone = seeded.query(Zone).first()
    farmer.notify_min_severity = "critical"
    alert = alerts.raise_alert(seeded, Finding("low_pressure", "warning", "low", {"pressure_bar": 0.5, "min_bar": 0.8}),
                               greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
    assert seeded.query(Notification).count() == 0
    alerts.raise_alert(seeded, Finding("low_pressure", "critical", "very low", {"pressure_bar": 0.2, "min_bar": 0.8}),
                       greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
    assert seeded.query(Notification).filter_by(alert_id=alert.id).count() == 2  # escalated → notified


def test_hourly_limit(seeded, farmer):
    object.__setattr__(notifications.settings, "notify_max_per_hour", 2)
    try:
        zones = seeded.query(Zone).all()
        for z in zones:
            _leak(seeded, z)
        statuses = [n.status for n in seeded.query(Notification).order_by(Notification.id)]
        assert statuses.count("pending") == 2 and statuses.count("skipped") == 4
    finally:
        object.__setattr__(notifications.settings, "notify_max_per_hour", 6)


def test_failed_sends_are_retried_then_marked_failed(seeded, farmer):
    class Broken:
        def send(self, channel, to, body):
            raise SendError("HTTP 500")

    notifications.set_provider("sms", Broken())
    notifications.set_provider("whatsapp", Broken())
    _leak(seeded, seeded.query(Zone).first())
    for n in seeded.query(Notification).all():
        n.next_attempt_at = None
    assert notifications.dispatch_pending(seeded)["retry"] == 2
    for _ in range(3):
        for n in seeded.query(Notification).all():
            n.next_attempt_at = None
        notifications.dispatch_pending(seeded)
    assert {(n.status, n.attempts) for n in seeded.query(Notification).all()} == {("failed", 4)}


def test_approval_messages_once_per_zone(seeded, farmer):
    zone = seeded.query(Zone).filter(Zone.automation_mode == "approval").first()
    rec = Recommendation(zone_id=zone.id, should_irrigate=True, urgency="now", volume_l=420.0, duration_min=6.0,
                         gross_mm=0.7, etc_mm=3.0, daily_requirement_l=3000, depletion_pct=30, confidence="high",
                         details={}, status="pending")
    seeded.add(rec)
    seeded.flush()
    assert len(notifications.notify_approval(seeded, zone, rec)) == 2
    assert "420" in seeded.query(Notification).first().body
    assert notifications.notify_approval(seeded, zone, rec) == []  # not again within 3 h
    zone.automation_mode = "manual"
    seeded.query(Notification).delete()
    assert notifications.notify_approval(seeded, zone, rec) == []


def test_test_message_endpoint(client):
    assert client.post("/api/auth/test-notification").status_code == 422
    client.patch("/api/auth/me", json={"phone": "+212600000000", "notify_channels": ["whatsapp"], "language": "en"})
    sent = client.post("/api/auth/test-notification").json()
    assert sent[0]["channel"] == "whatsapp" and sent[0]["body"].startswith("[OEPP] Test message")
    assert client.get("/api/auth/notifications").json()[0]["id"] == sent[0]["id"]


def test_providers_report_missing_configuration():
    with pytest.raises(SendError, match="TWILIO_ACCOUNT_SID"):
        notifications.TwilioProvider().send("sms", "+212600000000", "x")
    with pytest.raises(SendError, match="WHATSAPP_CLOUD_TOKEN"):
        notifications.WhatsAppCloudProvider().send("whatsapp", "+212600000000", "x")


# ---- exports ---------------------------------------------------------------

def test_csv_exports(client, anon):
    z = _zone1(client)
    ev = client.post(f"/api/zones/{z['id']}/irrigate", json={"duration_min": 10}).json()
    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "open", "event_id": ev["id"]})
    client.post("/api/actuators/gh1-z1-valve/state", json={"state": "closed", "event_id": ev["id"], "volume_l": 700})
    r = client.get("/api/exports/irrigation.csv?days=1")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.lstrip("\ufeff").strip().splitlines()
    assert lines[0].startswith("event_id,greenhouse,zone") and len(lines) == 2
    assert ",700.0," in lines[1] and ",0.7," in lines[1]  # 700 L on 1000 m² = 0.7 mm
    water = client.get("/api/exports/water.csv?days=1").text
    assert "Zone 1" in water
    assert anon.get("/api/exports/water.csv").status_code == 401
