"""Irrigation execution: commands to valve controllers and irrigation event lifecycle.

Command flow (MQTT)::

    backend  → {prefix}/{device_id}/actuator/{actuator_key}/cmd
               {"action": "open", "duration_s": 900, "event_id": 42}
    device   → {prefix}/{device_id}/actuator/{actuator_key}/state
               {"state": "open", "event_id": 42}
               {"state": "closed", "event_id": 42, "volume_l": 315.2}

The controller is responsible for closing the valve after ``duration_s`` even
if it loses its connection to the backend (fail-safe), and for publishing its
state changes.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import as_utc, utcnow
from ..models import Actuator, DeviceCommand, IrrigationEvent, Recommendation, Zone
from . import zone_state

log = logging.getLogger(__name__)

MAX_DURATION_MIN = 180


class IrrigationError(Exception):
    """A refused irrigation command; `code` and `params` let the API word it in the user's language."""

    def __init__(self, text: str, code: str = "", **params) -> None:
        super().__init__(text)
        self.code = code
        self.params = params

    def message(self) -> dict:
        return {"code": self.code, "params": self.params, "text": str(self)}


class CommandPublisher(Protocol):
    def publish(self, topic: str, payload: dict) -> bool:
        """Send a command; return True if it was handed to a transport."""
        ...


class OutboxOnlyPublisher:
    """No broker configured: commands stay in the outbox until the device polls them over HTTP."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict]] = []

    def publish(self, topic: str, payload: dict) -> bool:
        self.sent.append((topic, payload))
        log.info("command queued for HTTP polling %s %s", topic, json.dumps(payload))
        return False


class MqttPublisher:
    def __init__(self, client) -> None:
        self.client = client

    def publish(self, topic: str, payload: dict) -> bool:
        # QoS 1: the controller must receive the command at least once; event_id makes it idempotent.
        info = self.client.publish(topic, json.dumps(payload), qos=1)
        return info.rc == 0


_publisher: CommandPublisher = OutboxOnlyPublisher()


def set_publisher(p: CommandPublisher) -> None:
    global _publisher
    _publisher = p


def get_publisher() -> CommandPublisher:
    return _publisher


def command_topic(actuator: Actuator) -> str:
    return f"{settings.mqtt_prefix}/{actuator.device_id}/actuator/{actuator.key}/cmd"


def send_command(session: Session, actuator: Actuator, payload: dict) -> DeviceCommand:
    cmd = DeviceCommand(
        device_id=actuator.device_id, actuator_key=actuator.key, topic=command_topic(actuator), payload=payload,
        created_at=utcnow(),
    )
    session.add(cmd)
    session.flush()
    cmd.payload = {**payload, "command_id": cmd.id}
    if get_publisher().publish(cmd.topic, cmd.payload):
        cmd.delivered_at = utcnow()
        cmd.delivered_via = "mqtt"
    return cmd


def pending_commands(session: Session, device_id: str) -> list[DeviceCommand]:
    """Commands not yet delivered to an HTTP-polling device; marks them delivered."""
    cmds = list(session.scalars(
        select(DeviceCommand)
        .where(DeviceCommand.device_id == device_id, DeviceCommand.delivered_at.is_(None))
        .order_by(DeviceCommand.id)
    ))
    for c in cmds:
        c.delivered_at = utcnow()
        c.delivered_via = "http"
    return cmds


def zone_valve(session: Session, zone: Zone) -> Actuator:
    valve = session.scalars(
        select(Actuator).where(Actuator.zone_id == zone.id, Actuator.kind == "valve")
    ).first()
    if valve is None:
        raise IrrigationError(f"Zone '{zone.name}' has no valve configured", "no_valve", zone=zone.name)
    return valve


def start_irrigation(
    session: Session,
    zone: Zone,
    *,
    duration_min: float,
    source: str,
    recommendation: Recommendation | None = None,
    planned_volume_l: float | None = None,
    note: str | None = None,
) -> IrrigationEvent:
    if duration_min <= 0:
        raise IrrigationError("Duration must be positive")
    if duration_min > MAX_DURATION_MIN:
        raise IrrigationError(
            f"Duration is limited to {MAX_DURATION_MIN} minutes per irrigation", "duration_limit", max=MAX_DURATION_MIN
        )
    if zone_state.active_irrigation(session, zone.id):
        raise IrrigationError(f"Zone '{zone.name}' is already being irrigated", "already_irrigating", zone=zone.name)
    farm = zone.greenhouse.farm
    if farm.paused_at is not None:
        since = f"{as_utc(farm.paused_at):%Y-%m-%d %H:%M} UTC"
        raise IrrigationError(f"Farm in emergency stop since {since}", "farm_paused", since=since)

    system_flow_lph = zone.emitter_count * zone.emitter_flow_lph
    if planned_volume_l is None and system_flow_lph > 0:
        planned_volume_l = system_flow_lph * duration_min / 60

    if zone.max_daily_volume_l and planned_volume_l:
        midnight = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        used = zone_state.volume_since(session, zone.id, midnight)
        if used + planned_volume_l > zone.max_daily_volume_l:
            raise IrrigationError(
                f"Daily limit for '{zone.name}' would be exceeded "
                f"({used:.0f} L used + {planned_volume_l:.0f} L > {zone.max_daily_volume_l:.0f} L)",
                "daily_limit", zone=zone.name, used=float(used), planned=float(planned_volume_l),
                limit=float(zone.max_daily_volume_l),
            )

    valve = zone_valve(session, zone)
    event = IrrigationEvent(
        zone_id=zone.id,
        recommendation_id=recommendation.id if recommendation else None,
        source=source,
        status="requested",
        requested_at=utcnow(),
        planned_duration_min=round(duration_min, 2),
        planned_volume_l=round(planned_volume_l, 1) if planned_volume_l else None,
        moisture_before=zone_state.latest_zone_value(session, zone, "soil_moisture"),
        note=note,
    )
    session.add(event)
    session.flush()
    if recommendation is not None:
        recommendation.status = "executed"
    send_command(session, valve, {"action": "open", "duration_s": int(round(duration_min * 60)), "event_id": event.id})
    return event


def stop_irrigation(session: Session, zone: Zone, reason: str = "stopped by user") -> IrrigationEvent | None:
    valve = zone_valve(session, zone)
    event = zone_state.active_irrigation(session, zone.id)
    send_command(session, valve, {"action": "close", "event_id": event.id if event else None})
    if event is not None:
        event.note = ((event.note + "; ") if event.note else "") + reason
        if event.status == "requested":
            event.status = "cancelled"
            event.ended_at = utcnow()
    return event


def _integrate_flow(session: Session, zone_id: int, start, end) -> float | None:
    rows = zone_state.readings(session, metric="water_flow", zone_id=zone_id, since=start, until=end)
    if len(rows) < 2:
        return None
    total = 0.0
    for a, b in zip(rows, rows[1:]):
        minutes = (as_utc(b.time) - as_utc(a.time)).total_seconds() / 60
        total += (a.value + b.value) / 2 * minutes  # trapezoid, L/min × min
    return total


def handle_actuator_state(session: Session, actuator_key: str, payload: dict) -> None:
    actuator = session.scalars(select(Actuator).where(Actuator.key == actuator_key)).first()
    if actuator is None:
        log.warning("state for unknown actuator %s", actuator_key)
        return
    state = str(payload.get("state", "unknown"))
    now = utcnow()
    actuator.state = state
    actuator.state_changed_at = now
    if actuator.zone_id is None:
        return

    event = None
    if payload.get("event_id") is not None:
        try:
            event = session.get(IrrigationEvent, int(payload["event_id"]))
        except (TypeError, ValueError):
            event = None
        if event is not None and event.zone_id != actuator.zone_id:
            log.warning("state of %s refers to event %s of another zone; ignored", actuator_key, event.id)
            event = None
    if event is None:
        event = zone_state.active_irrigation(session, actuator.zone_id)
    if event is None:
        return

    if state == "open" and event.status == "requested":
        event.status = "running"
        event.started_at = now
    elif state == "closed" and event.status in ("requested", "running"):
        event.status = "completed" if event.started_at else "failed"
        event.ended_at = now
        volume = payload.get("volume_l")
        if volume is None and event.started_at:
            volume = _integrate_flow(session, actuator.zone_id, as_utc(event.started_at), now)
        event.actual_volume_l = round(float(volume), 1) if volume is not None else None
        if event.status == "completed":
            from . import notifications  # local import: notifications imports this module's callers
            notifications.notify_irrigation_done(session, session.get(Zone, actuator.zone_id), event)


def timeout_stale_requests(session: Session, timeout_min: int = 5) -> list[IrrigationEvent]:
    """Mark commands the controller never acknowledged as failed."""
    cutoff = utcnow() - timedelta(minutes=timeout_min)
    stale = list(session.scalars(
        select(IrrigationEvent).where(IrrigationEvent.status == "requested", IrrigationEvent.requested_at < cutoff)
    ))
    for e in stale:
        e.status = "failed"
        e.ended_at = utcnow()
        e.note = ((e.note + "; ") if e.note else "") + "controller did not acknowledge the command"
    return stale


def emergency_stop(session: Session, farm, by: str) -> dict:
    """Close every valve of the farm, cancel undelivered commands, pause schedules and automatic mode."""
    from . import notifications

    now = utcnow()
    cancelled = 0
    zones = [z for gh in farm.greenhouses for z in gh.zones]
    device_ids = {a.device_id for z in zones for a in z.actuators}
    for cmd in session.scalars(select(DeviceCommand).where(
        DeviceCommand.device_id.in_(device_ids), DeviceCommand.delivered_at.is_(None)
    )) if device_ids else []:
        cmd.delivered_at = now
        cmd.delivered_via = "cancelled"
        cancelled += 1
    closed = 0
    for zone in zones:
        for valve in zone.actuators:
            send_command(session, valve, {"action": "close", "event_id": None, "reason": "emergency_stop"})
            closed += 1
        event = zone_state.active_irrigation(session, zone.id)
        if event is not None:
            event.note = ((event.note + "; ") if event.note else "") + f"emergency stop by {by}"
            if event.status == "requested":
                event.status = "cancelled"
                event.ended_at = now
    farm.paused_at = now
    farm.paused_by = by
    notifications.notify_emergency_stop(session, farm, by)
    return {"valves_closed": closed, "commands_cancelled": cancelled, "paused_at": now.isoformat()}


def resume(session: Session, farm) -> None:
    farm.paused_at = None
    farm.paused_by = None
