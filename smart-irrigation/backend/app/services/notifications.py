"""SMS and WhatsApp notifications for alerts and irrigations waiting for approval.

Messages are first written to the ``notifications`` outbox in the same
transaction as the alert, then sent by the worker (``dispatch_pending``) with
retries. Providers:

* ``console``: writes the message to the log (development, tests);
* ``twilio``: SMS and WhatsApp through the Twilio Messages API;
* ``whatsapp_cloud``: WhatsApp through Meta's Cloud API. Meta only delivers
  free text inside a 24 h conversation window opened by the user; outside it a
  pre-approved template is required (configure one before going live).
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import as_utc, utcnow
from ..i18n import render, translate
from ..models import Alert, FarmMember, Greenhouse, Notification, Recommendation, User, Zone

log = logging.getLogger(__name__)

SEVERITY_RANK = {"info": 1, "warning": 2, "critical": 3}
MAX_ATTEMPTS = 4
RETRY_MINUTES = (1, 5, 15)
APPROVAL_REPEAT_HOURS = 3  # one "irrigation waiting" message per zone and user in this window
CHANNELS = ("sms", "whatsapp")


class SendError(Exception):
    pass


class Provider(Protocol):
    def send(self, channel: str, to: str, body: str) -> str:
        """Send one message; return the provider's message id or raise SendError."""
        ...


class ConsoleProvider:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, channel: str, to: str, body: str) -> str:
        self.sent.append((channel, to, body))
        log.info("[%s → %s] %s", channel, to, body.replace("\n", " | "))
        return f"console-{len(self.sent)}"


def _post(url: str, data: bytes, headers: dict[str, str]) -> dict:
    req = urllib.request.Request(url, data=data, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        detail = e.read()[:500].decode(errors="replace")
        raise SendError(f"HTTP {e.code}: {detail}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise SendError(str(e)) from None


class TwilioProvider:
    def send(self, channel: str, to: str, body: str) -> str:
        sid, token = settings.twilio_account_sid, settings.twilio_auth_token
        if not sid or not token:
            raise SendError("TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN are not set")
        if channel == "whatsapp":
            if not settings.twilio_whatsapp_from:
                raise SendError("TWILIO_WHATSAPP_FROM is not set")
            fields = {"To": f"whatsapp:{to}", "From": f"whatsapp:{settings.twilio_whatsapp_from}", "Body": body}
        else:
            if not settings.twilio_from:
                raise SendError("TWILIO_FROM is not set")
            sender = "MessagingServiceSid" if settings.twilio_from.startswith("MG") else "From"
            fields = {"To": to, sender: settings.twilio_from, "Body": body}
        auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
        res = _post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            urllib.parse.urlencode(fields).encode(),
            {"Authorization": f"Basic {auth}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        return str(res.get("sid", ""))


class WhatsAppCloudProvider:
    def send(self, channel: str, to: str, body: str) -> str:
        if not settings.whatsapp_cloud_token or not settings.whatsapp_phone_number_id:
            raise SendError("WHATSAPP_CLOUD_TOKEN / WHATSAPP_PHONE_NUMBER_ID are not set")
        payload = {
            "messaging_product": "whatsapp",
            "to": to.lstrip("+"),
            "type": "text",
            "text": {"body": body, "preview_url": False},
        }
        res = _post(
            f"https://graph.facebook.com/v20.0/{settings.whatsapp_phone_number_id}/messages",
            json.dumps(payload).encode(),
            {"Authorization": f"Bearer {settings.whatsapp_cloud_token}", "Content-Type": "application/json"},
        )
        messages = res.get("messages") or [{}]
        return str(messages[0].get("id", ""))


_PROVIDERS = {"console": ConsoleProvider, "twilio": TwilioProvider, "whatsapp_cloud": WhatsAppCloudProvider}
_override: dict[str, Provider] = {}


def set_provider(channel: str, provider: Provider | None) -> None:
    """Replace the provider of a channel (tests); None restores the configured one."""
    if provider is None:
        _override.pop(channel, None)
    else:
        _override[channel] = provider


def provider_for(channel: str) -> Provider:
    if channel in _override:
        return _override[channel]
    name = settings.whatsapp_provider if channel == "whatsapp" else settings.sms_provider
    cls = _PROVIDERS.get(name)
    if cls is None:
        raise SendError(f"unknown provider '{name}' for {channel}")
    if name == "console":  # keep one console provider per channel so tests can read what was sent
        _override[channel] = cls()
        return _override[channel]
    return cls()


# ---- who receives what -----------------------------------------------------

def _recipients(session: Session, farm_id: int, min_role: str = "viewer") -> list[User]:
    ranks = {"viewer": 1, "manager": 2, "owner": 3}
    members = session.scalars(
        select(FarmMember).where(FarmMember.farm_id == farm_id)
    ).all()
    users = []
    for m in members:
        u = m.user
        if ranks.get(m.role, 0) >= ranks[min_role] and u.active and u.phone and u.notify_channels:
            users.append(u)
    return users


def _sent_last_hour(session: Session, user_id: int) -> int:
    since = utcnow() - timedelta(hours=1)
    return session.scalar(
        select(func.count()).select_from(Notification)
        .where(Notification.user_id == user_id, Notification.created_at >= since, Notification.status != "skipped")
    ) or 0


def _queue(session: Session, user: User, topic: str, body: str, *, alert_id=None, recommendation_id=None,
           rate_limited: bool = True) -> list[Notification]:
    out = []
    over_limit = rate_limited and _sent_last_hour(session, user.id) >= settings.notify_max_per_hour
    for channel in user.notify_channels or []:
        if channel not in CHANNELS:
            continue
        n = Notification(
            user_id=user.id, topic=topic, channel=channel, to=user.phone, body=body[:1500],
            alert_id=alert_id, recommendation_id=recommendation_id, created_at=utcnow(),
            status="skipped" if over_limit else "pending",
            error="hourly limit reached" if over_limit else None,
            next_attempt_at=utcnow(),
        )
        session.add(n)
        out.append(n)
    return out


def _place(zone: Zone | None, gh: Greenhouse | None) -> str:
    if zone is not None:
        return f"{zone.greenhouse.name} · {zone.name}"
    return gh.name if gh is not None else "—"


def alert_text(alert: Alert, lang: str) -> str:
    return translate(alert.kind, alert.details or {}, lang) or alert.message


def notify_alert(session: Session, alert: Alert) -> list[Notification]:
    """Queue messages for a new (or escalated) alert to the farm members who asked for them."""
    zone = session.get(Zone, alert.zone_id) if alert.zone_id else None
    gh = session.get(Greenhouse, alert.greenhouse_id) if alert.greenhouse_id else (zone.greenhouse if zone else None)
    if gh is None:
        return []
    url = f"{settings.public_url.rstrip('/')}/alerts"
    out = []
    for user in _recipients(session, gh.farm_id):
        if SEVERITY_RANK.get(alert.severity, 0) < SEVERITY_RANK.get(user.notify_min_severity, 3):
            continue
        body = render(
            {"code": "notify_alert", "params": {
                "severity": alert.severity, "place": _place(zone, gh),
                "message": alert_text(alert, user.language), "url": url,
            }},
            user.language,
        )
        out += _queue(session, user, f"alert:{alert.id}", body, alert_id=alert.id)
    return out


def notify_approval(session: Session, zone: Zone, rec: Recommendation) -> list[Notification]:
    """Tell managers that an irrigation waits for their approval (at most once per zone every few hours)."""
    if zone.automation_mode != "approval" or not rec.should_irrigate or rec.status != "pending":
        return []
    topic = f"approval:zone:{zone.id}"
    since = utcnow() - timedelta(hours=APPROVAL_REPEAT_HOURS)
    url = f"{settings.public_url.rstrip('/')}/zones/{zone.id}"
    out = []
    for user in _recipients(session, zone.greenhouse.farm_id, min_role="manager"):
        if not user.notify_approvals:
            continue
        recent = session.scalar(select(func.count()).select_from(Notification).where(
            Notification.user_id == user.id, Notification.topic == topic, Notification.created_at >= since,
        ))
        if recent:
            continue
        body = render(
            {"code": "notify_approval", "params": {
                "place": _place(zone, None), "volume": float(rec.volume_l), "duration": float(rec.duration_min),
                "url": url,
            }},
            user.language,
        )
        out += _queue(session, user, topic, body, recommendation_id=rec.id)
    return out


def notify_irrigation_done(session: Session, zone: Zone, event) -> list[Notification]:
    """Tell the members who asked for it that an irrigation finished, with the volume applied."""
    volume = event.actual_volume_l if event.actual_volume_l is not None else (event.planned_volume_l or 0.0)
    duration = event.planned_duration_min
    if event.started_at and event.ended_at:
        duration = (as_utc(event.ended_at) - as_utc(event.started_at)).total_seconds() / 60
    out = []
    for user in _recipients(session, zone.greenhouse.farm_id):
        if not user.notify_irrigation_done:
            continue
        body = render({"code": "notify_irrigation_done", "params": {
            "place": _place(zone, None), "volume": float(volume), "duration": float(duration),
        }}, user.language)
        out += _queue(session, user, f"irrigation:{event.id}", body)
    return out


def notify_emergency_stop(session: Session, farm, by: str) -> list[Notification]:
    """Every member with a phone is told, whatever their preferences: valves were ordered shut."""
    out = []
    for user in _recipients(session, farm.id):
        body = render({"code": "notify_emergency_stop", "params": {"farm": farm.name, "by": by}}, user.language)
        out += _queue(session, user, f"emergency:{farm.id}", body, rate_limited=False)
    return out


def notify_test(session: Session, user: User) -> list[Notification]:
    body = render({"code": "notify_test", "params": {}}, user.language)
    return _queue(session, user, "test", body, rate_limited=False)


# ---- sending ---------------------------------------------------------------

def dispatch_pending(session: Session, limit: int = 100) -> dict:
    """Send due messages; failures are retried with back-off, then marked failed."""
    now = utcnow()
    stats = {"sent": 0, "failed": 0, "retry": 0}
    due = session.scalars(
        select(Notification).where(Notification.status == "pending").order_by(Notification.id).limit(limit)
    ).all()
    for n in due:
        if n.next_attempt_at is not None and as_utc(n.next_attempt_at) > now:
            continue
        n.attempts += 1
        try:
            n.provider_id = provider_for(n.channel).send(n.channel, n.to, n.body)
            n.status, n.sent_at, n.error = "sent", utcnow(), None
            stats["sent"] += 1
        except SendError as e:
            n.error = str(e)[:1000]
            if n.attempts >= MAX_ATTEMPTS:
                n.status = "failed"
                stats["failed"] += 1
                log.error("notification %s failed for good: %s", n.id, e)
            else:
                n.next_attempt_at = now + timedelta(minutes=RETRY_MINUTES[min(n.attempts - 1, len(RETRY_MINUTES) - 1)])
                stats["retry"] += 1
                log.warning("notification %s failed (attempt %s): %s", n.id, n.attempts, e)
    return stats
