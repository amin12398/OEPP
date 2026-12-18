"""Device registry, heartbeats, calibration and data quality."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import Actuator, Device, Greenhouse, IngestRejection, Measurement, Sensor, SensorCalibration

OFFLINE_AFTER_MIN = 30


def farm_of_device_id(session: Session, device_id: str) -> int | None:
    """Farm of a device: from its registration, else from the sensors or valves wired to it."""
    dev = session.scalars(select(Device).where(Device.device_id == device_id)).first()
    if dev is not None:
        return dev.farm_id
    gh_id = session.scalars(select(Sensor.greenhouse_id).where(Sensor.device_id == device_id)).first()
    if gh_id is not None:
        gh = session.get(Greenhouse, gh_id)
        return gh.farm_id if gh else None
    act = session.scalars(select(Actuator).where(Actuator.device_id == device_id)).first()
    if act is not None and act.zone is not None:
        return act.zone.greenhouse.farm_id
    return None


def ensure_device(session: Session, device_id: str, farm_id: int | None = None) -> Device | None:
    """The registered device, created on first contact when its farm is known."""
    dev = session.scalars(select(Device).where(Device.device_id == device_id)).first()
    if dev is not None:
        return dev
    farm_id = farm_id if farm_id is not None else farm_of_device_id(session, device_id)
    if farm_id is None:
        return None
    dev = Device(device_id=device_id, farm_id=farm_id, name=device_id, created_at=utcnow())
    session.add(dev)
    session.flush()
    return dev


def touch(session: Session, device_ids: set[str]) -> None:
    now = utcnow()
    for device_id in device_ids:
        dev = ensure_device(session, device_id)
        if dev is not None and (dev.last_seen_at is None or as_utc(dev.last_seen_at) < now):
            dev.last_seen_at = now


def heartbeat(session: Session, device_id: str, payload: dict, farm_id: int | None = None) -> Device | None:
    """Status message from a controller: firmware, signal, supply voltage, uptime, buffered readings."""
    dev = ensure_device(session, device_id, farm_id)
    if dev is None:
        return None
    now = utcnow()
    dev.last_seen_at = now
    dev.last_status_at = now

    def num(key, cast=float):
        try:
            return cast(payload[key]) if payload.get(key) is not None else None
        except (TypeError, ValueError):
            return None

    if payload.get("fw"):
        dev.firmware_version = str(payload["fw"])[:40]
    for attr, key, cast in (("rssi_dbm", "rssi", float), ("supply_v", "supply_v", float),
                            ("uptime_s", "uptime_s", int), ("buffered", "buffered", int)):
        v = num(key, cast)
        if v is not None:
            setattr(dev, attr, v)
    if payload.get("online") is False:  # MQTT last will: the broker reports an unclean disconnect
        dev.last_seen_at = as_utc(dev.last_seen_at) - timedelta(minutes=OFFLINE_AFTER_MIN) if dev.last_seen_at else None
    return dev


def is_online(dev_last_seen, now=None) -> bool:
    now = now or utcnow()
    return dev_last_seen is not None and as_utc(dev_last_seen) >= now - timedelta(minutes=OFFLINE_AFTER_MIN)


# ---- calibration -------------------------------------------------------------

class CalibrationError(ValueError):
    pass


def calibrate(
    session: Session,
    sensor: Sensor,
    *,
    method: str,
    gain: float | None = None,
    offset: float | None = None,
    points: list[dict] | None = None,
    notes: str | None = None,
    by: str | None = None,
) -> SensorCalibration:
    """Record a calibration; the sensor's current gain/offset apply to readings received from now on.

    * ``offset``: value = raw + offset
    * ``linear``: value = gain × raw + offset
    * ``two_point``: gain and offset from two (raw, reference) pairs, e.g. dry and saturated soil samples
    * ``reset``: back to raw values
    """
    points = points or []
    if method == "offset":
        if offset is None:
            raise CalibrationError("offset is required")
        g, o = 1.0, float(offset)
    elif method == "linear":
        if gain is None or offset is None:
            raise CalibrationError("gain and offset are required")
        g, o = float(gain), float(offset)
    elif method == "two_point":
        if len(points) != 2:
            raise CalibrationError("two points are required")
        (r1, v1), (r2, v2) = ((float(p["raw"]), float(p["reference"])) for p in points)
        if r1 == r2:
            raise CalibrationError("the two raw values must differ")
        g = (v2 - v1) / (r2 - r1)
        o = v1 - g * r1
    elif method == "reset":
        g, o = 1.0, 0.0
    else:
        raise CalibrationError(f"unknown method {method}")
    if g <= 0 or g > 100:
        raise CalibrationError("gain out of range (0, 100]")
    cal = SensorCalibration(
        sensor_id=sensor.id, created_at=utcnow(), method=method, gain=round(g, 6), offset=round(o, 6),
        points=points, notes=notes, created_by=by,
    )
    session.add(cal)
    if method == "reset":
        sensor.cal_gain = sensor.cal_offset = None
    else:
        sensor.cal_gain, sensor.cal_offset = cal.gain, cal.offset
    sensor.calibrated_at = cal.created_at
    session.flush()
    return cal


def apply_calibration(sensor: Sensor, raw: float) -> float:
    if sensor.cal_gain is None and sensor.cal_offset is None:
        return raw
    return (sensor.cal_gain if sensor.cal_gain is not None else 1.0) * raw + (sensor.cal_offset or 0.0)


# ---- data quality -----------------------------------------------------------

def data_quality(session: Session, farm_id: int, hours: int = 24) -> dict:
    """Completeness, largest gap and rejections per sensor over the last hours."""
    now = utcnow()
    since = now - timedelta(hours=hours)
    gh_ids = list(session.scalars(select(Greenhouse.id).where(Greenhouse.farm_id == farm_id)))
    periods = {d.device_id: d.sample_period_s for d in session.scalars(select(Device).where(Device.farm_id == farm_id))}
    sensors = list(session.scalars(
        select(Sensor).where(Sensor.greenhouse_id.in_(gh_ids), Sensor.active.is_(True)).order_by(Sensor.key)
    )) if gh_ids else []
    rejected = dict(session.execute(
        select(IngestRejection.sensor_id, func.count()).where(
            IngestRejection.farm_id == farm_id, IngestRejection.at >= since
        ).group_by(IngestRejection.sensor_id)
    ).all())
    rows = []
    for s in sensors:
        times = [as_utc(t) for t in session.scalars(
            select(Measurement.time).where(Measurement.sensor_id == s.id, Measurement.time >= since)
            .order_by(Measurement.time)
        )]
        period = max(1, periods.get(s.device_id, 15))
        expected = int(hours * 3600 / period)
        edges = [since, *times, now]
        largest_gap_min = max((b - a).total_seconds() for a, b in zip(edges, edges[1:])) / 60
        rows.append({
            "sensor_id": s.id, "sensor": s.key, "metric": s.metric, "zone_id": s.zone_id, "device_id": s.device_id,
            "received": len(times), "expected": expected,
            "completeness_pct": round(min(100.0, 100 * len(times) / expected), 1) if expected else None,
            "largest_gap_min": round(largest_gap_min, 1),
            "rejected": int(rejected.get(s.id, 0)),
            "last_seen_at": as_utc(s.last_seen_at).isoformat() if s.last_seen_at else None,
            "calibrated": s.cal_gain is not None or s.cal_offset is not None,
        })
    unknown = session.scalar(select(func.count()).select_from(IngestRejection).where(
        IngestRejection.farm_id == farm_id, IngestRejection.at >= since, IngestRejection.sensor_id.is_(None)
    )) or 0
    complete = [r["completeness_pct"] for r in rows if r["completeness_pct"] is not None]
    return {
        "hours": hours,
        "sensors": rows,
        "overall_completeness_pct": round(sum(complete) / len(complete), 1) if complete else None,
        "rejected_unknown_sensor": int(unknown),
    }
