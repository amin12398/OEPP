"""Farm operations: crop cycles, device registry and calibration, data quality, emergency stop,
weather, analytics and the audit trail."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..i18n import translate
from ..models import (
    Actuator, AuditLog, CropCycle, CropProfile, Device, Farm, Greenhouse, Sensor, SensorCalibration, Zone,
)
from ..services import analytics, audit, automation, devices, weather
from .deps import (
    Auth, Principal, SessionDep, UserAuth, client_ip, ensure_role, readable, writable,
)

router = APIRouter(prefix="/api")


# ---- crop cycles -----------------------------------------------------------

@router.get("/zones/{zone_id}/cycles", response_model=list[schemas.CropCycleOut])
def list_cycles(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    return session.scalars(
        select(CropCycle).where(CropCycle.zone_id == zone_id).order_by(CropCycle.planted_on.desc())
    ).all()


@router.post("/zones/{zone_id}/cycles", response_model=schemas.CropCycleOut, status_code=201)
def open_cycle(zone_id: int, body: schemas.CropCycleIn, request: Request, p: Principal = UserAuth,
               session: Session = SessionDep):
    """Start a crop cycle (transplanting). The zone's crop, planting date and plant count follow it."""
    zone = writable(session, p, Zone, zone_id)
    if session.get(CropProfile, body.crop_profile_id) is None:
        raise HTTPException(404, f"CropProfile {body.crop_profile_id} not found")
    if session.scalars(select(CropCycle).where(CropCycle.zone_id == zone_id, CropCycle.ended_on.is_(None))).first():
        raise HTTPException(409, translate("cycle_open", {}, p.language))
    if body.expected_end_on is not None and body.expected_end_on <= body.planted_on:
        raise HTTPException(422, "expected_end_on must be after planted_on")
    cycle = CropCycle(zone_id=zone_id, created_at=utcnow(), **body.model_dump())
    session.add(cycle)
    zone.crop_profile_id = body.crop_profile_id
    zone.planting_date = body.planted_on
    zone.stage_override = None
    if body.plant_count:
        zone.plant_count = body.plant_count
    session.flush()
    audit.record(session, p, "cycle.open", farm_id=zone.greenhouse.farm_id, obj=cycle,
                 details=body.model_dump(), ip=client_ip(request))
    session.commit()
    return cycle


@router.post("/cycles/{cycle_id}/close", response_model=schemas.CropCycleOut)
def close_cycle(cycle_id: int, body: schemas.CropCycleClose, request: Request, p: Principal = UserAuth,
                session: Session = SessionDep):
    cycle = writable(session, p, CropCycle, cycle_id)
    if cycle.ended_on is not None:
        raise HTTPException(409, "This cycle is already closed")
    if body.ended_on < cycle.planted_on:
        raise HTTPException(422, "ended_on must be on or after planted_on")
    cycle.ended_on = body.ended_on
    cycle.yield_kg = body.yield_kg
    if body.notes:
        cycle.notes = ((cycle.notes + "\n") if cycle.notes else "") + body.notes
    zone = session.get(Zone, cycle.zone_id)
    zone.stage_override = None
    audit.record(session, p, "cycle.close", farm_id=zone.greenhouse.farm_id, obj=cycle,
                 details=body.model_dump(), ip=client_ip(request))
    session.commit()
    return cycle


# ---- device registry -------------------------------------------------------

def _device_out(session: Session, dev: Device) -> dict:
    out = schemas.DeviceOut.model_validate(dev).model_dump()
    out["online"] = devices.is_online(dev.last_seen_at)
    out["sensors"] = session.scalar(select(func.count()).select_from(Sensor).where(Sensor.device_id == dev.device_id))
    out["actuators"] = session.scalar(
        select(func.count()).select_from(Actuator).where(Actuator.device_id == dev.device_id)
    )
    return out


@router.get("/farms/{farm_id}/devices", response_model=list[schemas.DeviceOut])
def list_devices(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    farm = readable(session, p, Farm, farm_id)
    # Controllers referenced by sensors or valves but never registered appear too.
    known = {d.device_id for d in session.scalars(select(Device).where(Device.farm_id == farm.id))}
    gh_ids = [g.id for g in farm.greenhouses]
    wired = set(session.scalars(select(Sensor.device_id).where(Sensor.greenhouse_id.in_(gh_ids)))) if gh_ids else set()
    zone_ids = [z.id for g in farm.greenhouses for z in g.zones]
    if zone_ids:
        wired |= set(session.scalars(select(Actuator.device_id).where(Actuator.zone_id.in_(zone_ids))))
    for device_id in sorted(wired - known):
        devices.ensure_device(session, device_id, farm.id)
    session.commit()
    devs = session.scalars(select(Device).where(Device.farm_id == farm.id).order_by(Device.device_id)).all()
    return [_device_out(session, d) for d in devs]


@router.post("/devices", response_model=schemas.DeviceOut, status_code=201)
def register_device(body: schemas.DeviceIn, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, body.farm_id)
    dev = Device(created_at=utcnow(), **body.model_dump())
    session.add(dev)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Device '{body.device_id}' is already registered") from None
    audit.record(session, p, "device.register", farm_id=body.farm_id, obj=dev, details=body.model_dump(),
                 ip=client_ip(request))
    session.commit()
    return _device_out(session, dev)


@router.patch("/devices/{dev_id}", response_model=schemas.DeviceOut)
def update_device(dev_id: int, body: schemas.DeviceUpdate, request: Request, p: Principal = UserAuth,
                  session: Session = SessionDep):
    dev = writable(session, p, Device, dev_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(dev, k, v)
    audit.record(session, p, "device.update", farm_id=dev.farm_id, obj=dev, details=changes, ip=client_ip(request))
    session.commit()
    return _device_out(session, dev)


@router.delete("/devices/{dev_id}", status_code=204)
def delete_device(dev_id: int, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    dev = writable(session, p, Device, dev_id, role="owner")
    audit.record(session, p, "device.delete", farm_id=dev.farm_id, obj=dev, details={"device_id": dev.device_id},
                 ip=client_ip(request))
    session.delete(dev)
    session.commit()


@router.post("/devices/{device_id}/status")
def report_status(device_id: str, payload: dict, p: Principal = Auth, session: Session = SessionDep):
    """HTTP equivalent of the MQTT status topic: heartbeat with firmware, signal and supply voltage."""
    if p.kind == "user" and not p.is_admin:
        raise HTTPException(403, "Use a device key")
    farm_id = devices.farm_of_device_id(session, device_id)
    if farm_id is None and p.kind == "device":
        farm_id = p.device_farm_id  # first contact of a controller with no sensor configured yet
    if farm_id is None or not p.can_read(farm_id):
        raise HTTPException(404, f"Device '{device_id}' not found")
    dev = devices.heartbeat(session, device_id, payload, farm_id)
    session.commit()
    return {"ok": True, "online": devices.is_online(dev.last_seen_at) if dev else False}


# ---- calibration and data quality ------------------------------------------

@router.get("/sensors/{sensor_id}/calibrations", response_model=list[schemas.CalibrationOut])
def list_calibrations(sensor_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Sensor, sensor_id)
    return session.scalars(
        select(SensorCalibration).where(SensorCalibration.sensor_id == sensor_id)
        .order_by(SensorCalibration.created_at.desc())
    ).all()


@router.post("/sensors/{sensor_id}/calibrations", response_model=schemas.CalibrationOut, status_code=201)
def calibrate_sensor(sensor_id: int, body: schemas.CalibrationIn, request: Request, p: Principal = UserAuth,
                     session: Session = SessionDep):
    """Record a field calibration. It applies to readings received from now on; past values keep theirs."""
    sensor = writable(session, p, Sensor, sensor_id)
    try:
        cal = devices.calibrate(
            session, sensor, method=body.method, gain=body.gain, offset=body.offset,
            points=[pt.model_dump() for pt in body.points], notes=body.notes, by=p.name,
        )
    except devices.CalibrationError as e:
        session.rollback()
        raise HTTPException(422, str(e)) from None
    gh = session.get(Greenhouse, sensor.greenhouse_id)
    audit.record(session, p, "sensor.calibrate", farm_id=gh.farm_id, obj=sensor,
                 details={"method": cal.method, "gain": cal.gain, "offset": cal.offset}, ip=client_ip(request))
    session.commit()
    return cal


@router.get("/farms/{farm_id}/data-quality")
def data_quality(farm_id: int, hours: int = 24, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Farm, farm_id)
    return devices.data_quality(session, farm_id, max(1, min(hours, 24 * 7)))


# ---- emergency stop --------------------------------------------------------

@router.post("/farms/{farm_id}/emergency-stop")
def emergency_stop(farm_id: int, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    """Close every valve, cancel queued commands, pause automatic mode and schedules until resumed."""
    farm = writable(session, p, Farm, farm_id)
    result = automation.emergency_stop(session, farm, p.name)
    audit.record(session, p, "farm.emergency_stop", farm_id=farm.id, obj=farm, details=result, ip=client_ip(request))
    session.commit()
    return result


@router.post("/farms/{farm_id}/resume")
def resume(farm_id: int, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    farm = writable(session, p, Farm, farm_id)
    was = farm.paused_at
    automation.resume(session, farm)
    audit.record(session, p, "farm.resume", farm_id=farm.id, obj=farm,
                 details={"paused_at": was.isoformat() if was else None}, ip=client_ip(request))
    session.commit()
    return {"ok": True}


# ---- weather ---------------------------------------------------------------

@router.get("/farms/{farm_id}/weather")
def farm_weather(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    """Outside weather (model values for the farm's coordinates): last 7 days and next 3."""
    farm = readable(session, p, Farm, farm_id)
    today = utcnow().date()
    rows = weather.days(session, farm.id, today - timedelta(days=7), today + timedelta(days=3))
    return {
        "provider": weather.settings.weather_provider,
        "latitude": farm.latitude,
        "longitude": farm.longitude,
        "today": today.isoformat(),
        "days": [weather.serialize(w) for w in rows],
    }


@router.post("/farms/{farm_id}/weather/refresh")
def refresh_weather(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    farm = writable(session, p, Farm, farm_id)
    if weather.provider() is None:
        raise HTTPException(409, "No weather provider configured (WEATHER_PROVIDER=none)")
    try:
        n = weather.refresh_farm(session, farm)
    except Exception as e:  # network or provider errors
        session.rollback()
        raise HTTPException(502, f"Weather provider unavailable: {e}") from None
    session.commit()
    return {"days": n}


# ---- analytics -------------------------------------------------------------

def _farm_zones(session: Session, farm: Farm, greenhouse_id: int | None = None) -> list[Zone]:
    return [z for g in farm.greenhouses if greenhouse_id in (None, g.id) for z in g.zones]


@router.get("/farms/{farm_id}/analytics")
def farm_analytics(farm_id: int, days: int = 14, greenhouse_id: int | None = None, p: Principal = UserAuth,
                   session: Session = SessionDep):
    """Water per day and zone, zone comparison (per m², per plant), frequency and trends."""
    farm = readable(session, p, Farm, farm_id)
    days = max(2, min(days, 90))
    zones = _farm_zones(session, farm, greenhouse_id)
    ids = [z.id for z in zones]
    water = analytics.daily_water(session, ids, days)
    return {
        "days": days,
        "water": water,
        "zones": analytics.zone_comparison(session, zones, days),
        "recommendations": analytics.recommendation_history(session, ids, days=days, limit=0) if ids else None,
    }


@router.get("/zones/{zone_id}/forecast")
def zone_forecast(zone_id: int, days: int = 3, p: Principal = UserAuth, session: Session = SessionDep):
    zone = readable(session, p, Zone, zone_id)
    return analytics.forecast(session, zone, max(1, min(days, 3)))


@router.get("/zones/{zone_id}/recommendation-history")
def zone_recommendation_history(zone_id: int, days: int = 30, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    return analytics.recommendation_history(session, [zone_id], days=max(1, min(days, 365)))


@router.get("/farms/{farm_id}/recommendation-history")
def farm_recommendation_history(farm_id: int, days: int = 30, p: Principal = UserAuth,
                                session: Session = SessionDep):
    farm = readable(session, p, Farm, farm_id)
    ids = [z.id for z in _farm_zones(session, farm)]
    if not ids:
        return {"days": days, "total": 0, "by_status": {}, "acceptance_pct": None, "adjusted": 0,
                "rejection_reasons": {}, "items": []}
    return analytics.recommendation_history(session, ids, days=max(1, min(days, 365)))


# ---- audit trail -----------------------------------------------------------

@router.get("/farms/{farm_id}/audit", response_model=list[schemas.AuditOut])
def farm_audit(farm_id: int, limit: int = 100, action: str | None = None, p: Principal = UserAuth,
               session: Session = SessionDep):
    farm = readable(session, p, Farm, farm_id)
    ensure_role(session, p, farm, "owner")
    q = select(AuditLog).where(AuditLog.farm_id == farm.id)
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    return session.scalars(q.order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(max(1, min(limit, 1000)))).all()
