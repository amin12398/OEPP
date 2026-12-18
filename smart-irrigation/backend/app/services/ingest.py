"""Validate and store sensor readings coming from devices (MQTT or HTTP)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..intelligence.validation import validate
from ..models import Greenhouse, IngestRejection, Measurement, Sensor, Zone
from . import devices, monitoring

log = logging.getLogger(__name__)

MAX_CLOCK_SKEW = timedelta(minutes=5)


@dataclass
class Reading:
    sensor: str  # sensor key
    value: float
    time: datetime | None = None


@dataclass
class IngestResult:
    accepted: int = 0
    rejected: list[dict] = field(default_factory=list)
    duplicates: int = 0


def parse_time(raw) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw, tz=timezone.utc)
    if isinstance(raw, datetime):
        return as_utc(raw)
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return as_utc(dt)


def ingest(
    session: Session,
    readings: list[Reading],
    *,
    run_checks: bool = True,
    allowed_greenhouses: set[int] | None = None,
    farm_id: int | None = None,
    device_id: str | None = None,
) -> IngestResult:
    """Store valid readings. `allowed_greenhouses` limits a device key to the sensors of its own farm."""
    result = IngestResult()
    now = utcnow()
    keys = {r.sensor for r in readings}
    sensors = {s.key: s for s in session.scalars(select(Sensor).where(Sensor.key.in_(keys)))}
    seen: set[tuple[datetime, int]] = set()
    hydraulic_zones: set[int] = set()
    seen_devices: set[str] = set()
    gh_farm: dict[int, int] = {}

    def farm_of(sensor: Sensor | None) -> int | None:
        if sensor is None:
            return farm_id
        if sensor.greenhouse_id not in gh_farm:
            gh = session.get(Greenhouse, sensor.greenhouse_id)
            gh_farm[sensor.greenhouse_id] = gh.farm_id if gh else None
        return gh_farm[sensor.greenhouse_id]

    def reject(r: Reading, sensor: Sensor | None, reason: str) -> None:
        result.rejected.append({"sensor": r.sensor, "reason": reason})
        # Kept for the data-quality report; readings for unknown sensors are only logged against a known farm.
        fid = farm_of(sensor)
        if fid is not None:
            session.add(IngestRejection(
                at=now, farm_id=fid, sensor_id=sensor.id if sensor else None, sensor_key=str(r.sensor)[:80],
                value=str(r.value)[:40], reason=reason[:200],
            ))

    for r in readings:
        sensor = sensors.get(r.sensor)
        if sensor is None or (allowed_greenhouses is not None and sensor.greenhouse_id not in allowed_greenhouses):
            reject(r, None, "unknown sensor")
            continue
        if not sensor.active:
            reject(r, sensor, "sensor disabled")
            continue
        try:
            raw = float(r.value)
        except (TypeError, ValueError):
            reject(r, sensor, "value is not a number")
            continue
        value = devices.apply_calibration(sensor, raw)
        reason = validate(sensor.metric, value)
        if reason:
            reject(r, sensor, reason)
            continue
        t = as_utc(r.time) if r.time else now
        if t > now + MAX_CLOCK_SKEW:
            reject(r, sensor, "timestamp in the future (device clock?)")
            continue
        t = t.replace(microsecond=(t.microsecond // 1000) * 1000)  # ms precision, stable PK
        pk = (t, sensor.id)
        if pk in seen or session.get(Measurement, pk) is not None:
            result.duplicates += 1
            continue
        seen.add(pk)
        session.add(Measurement(
            time=t, sensor_id=sensor.id, zone_id=sensor.zone_id,
            greenhouse_id=sensor.greenhouse_id, metric=sensor.metric, value=value,
            raw_value=raw if value != raw else None,
        ))
        seen_devices.add(sensor.device_id)
        if sensor.last_seen_at is None or t >= as_utc(sensor.last_seen_at):
            sensor.last_seen_at = t
            sensor.last_value = value
        result.accepted += 1
        if sensor.metric in ("water_flow", "water_pressure") and sensor.zone_id is not None:
            hydraulic_zones.add(sensor.zone_id)

    if device_id:
        seen_devices.add(device_id)
    devices.touch(session, seen_devices)
    session.flush()
    if run_checks:
        for zone_id in hydraulic_zones:
            zone = session.get(Zone, zone_id)
            if zone is not None:
                monitoring.check_zone_hydraulics(session, zone)
    return result
