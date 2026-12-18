"""Sensors, actuators and HTTP ingestion (for gateways that do not speak MQTT)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..intelligence.validation import unit_for
from ..models import Actuator, Greenhouse, Sensor, Zone
from ..services import automation, ingest
from .deps import (
    Auth, Principal, SessionDep, UserAuth, ensure_role, farm_id_of, greenhouse_ids_for, writable, zone_ids_for,
)

router = APIRouter(prefix="/api")


def _check_zone_in_greenhouse(session: Session, zone_id: int | None, greenhouse_id: int) -> None:
    if zone_id is None:
        return
    zone = session.get(Zone, zone_id)
    if zone is None or zone.greenhouse_id != greenhouse_id:
        raise HTTPException(422, "Zone does not belong to this greenhouse")


# ---- sensors ---------------------------------------------------------------

@router.get("/sensors", response_model=list[schemas.SensorOut])
def list_sensors(zone_id: int | None = None, greenhouse_id: int | None = None, p: Principal = UserAuth,
                 session: Session = SessionDep):
    q = select(Sensor).order_by(Sensor.id)
    if zone_id is not None:
        q = q.where(Sensor.zone_id == zone_id)
    if greenhouse_id is not None:
        q = q.where(Sensor.greenhouse_id == greenhouse_id)
    allowed = greenhouse_ids_for(session, p)
    if allowed is not None:
        q = q.where(Sensor.greenhouse_id.in_(allowed))
    return session.scalars(q).all()


@router.post("/sensors", response_model=schemas.SensorOut, status_code=201)
def create_sensor(body: schemas.SensorIn, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Greenhouse, body.greenhouse_id)
    _check_zone_in_greenhouse(session, body.zone_id, body.greenhouse_id)
    sensor = Sensor(**body.model_dump(), unit=unit_for(body.metric))
    session.add(sensor)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Sensor key '{body.key}' already exists") from None
    return sensor


@router.patch("/sensors/{sensor_id}", response_model=schemas.SensorOut)
def update_sensor(sensor_id: int, body: schemas.SensorUpdate, p: Principal = UserAuth, session: Session = SessionDep):
    sensor = writable(session, p, Sensor, sensor_id)
    changes = body.model_dump(exclude_unset=True)
    if "zone_id" in changes:
        _check_zone_in_greenhouse(session, changes["zone_id"], sensor.greenhouse_id)
    for k, v in changes.items():
        setattr(sensor, k, v)
    session.commit()
    return sensor


@router.delete("/sensors/{sensor_id}", status_code=204)
def delete_sensor(sensor_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    session.delete(writable(session, p, Sensor, sensor_id, role="owner"))
    session.commit()


# ---- actuators -------------------------------------------------------------

@router.get("/actuators", response_model=list[schemas.ActuatorOut])
def list_actuators(zone_id: int | None = None, p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Actuator).order_by(Actuator.id)
    if zone_id is not None:
        q = q.where(Actuator.zone_id == zone_id)
    allowed = zone_ids_for(session, p)
    if allowed is not None:
        q = q.where(Actuator.zone_id.in_(allowed))
    return session.scalars(q).all()


def _require_zone_access(session: Session, p: Principal, zone_id: int | None) -> None:
    if zone_id is None:
        if not p.is_admin:
            raise HTTPException(422, "An actuator must be attached to a zone")
        return
    writable(session, p, Zone, zone_id)


@router.post("/actuators", response_model=schemas.ActuatorOut, status_code=201)
def create_actuator(body: schemas.ActuatorIn, p: Principal = UserAuth, session: Session = SessionDep):
    _require_zone_access(session, p, body.zone_id)
    actuator = Actuator(**body.model_dump())
    session.add(actuator)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Actuator key '{body.key}' already exists") from None
    return actuator


@router.patch("/actuators/{actuator_id}", response_model=schemas.ActuatorOut)
def update_actuator(actuator_id: int, body: schemas.ActuatorUpdate, p: Principal = UserAuth,
                    session: Session = SessionDep):
    actuator = session.get(Actuator, actuator_id)
    if actuator is None:
        raise HTTPException(404, f"Actuator {actuator_id} not found")
    _require_zone_access(session, p, actuator.zone_id)
    changes = body.model_dump(exclude_unset=True)
    if "zone_id" in changes:
        _require_zone_access(session, p, changes["zone_id"])
    for k, v in changes.items():
        setattr(actuator, k, v)
    session.commit()
    return actuator


@router.delete("/actuators/{actuator_id}", status_code=204)
def delete_actuator(actuator_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    actuator = session.get(Actuator, actuator_id)
    if actuator is None:
        raise HTTPException(404, f"Actuator {actuator_id} not found")
    if actuator.zone_id is None:
        if not p.is_admin:
            raise HTTPException(404, f"Actuator {actuator_id} not found")
    else:
        ensure_role(session, p, session.get(Zone, actuator.zone_id), "owner")
    session.delete(actuator)
    session.commit()


# ---- device traffic (device keys, managers or the service token) -----------

def _require_device_writer(p: Principal) -> None:
    if p.kind == "device" or p.is_admin:
        return
    if p.kind == "user" and any(r in ("manager", "owner") for r in p.roles.values()):
        return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Use a device key or a manager account")


def _device_actuator(session: Session, p: Principal, key: str) -> Actuator:
    actuator = session.scalars(select(Actuator).where(Actuator.key == key)).first()
    if actuator is None:
        raise HTTPException(404, f"Actuator '{key}' not found")
    farm_id = farm_id_of(session, actuator)
    allowed = p.can_read(farm_id) if p.kind == "device" else p.has_role(farm_id, "manager")
    if not allowed:
        raise HTTPException(404, f"Actuator '{key}' not found")
    return actuator


@router.post("/ingest", response_model=schemas.IngestOut)
def ingest_readings(body: schemas.IngestIn, p: Principal = Auth, session: Session = SessionDep):
    _require_device_writer(p)
    allowed = None
    if not p.is_admin:
        if p.kind == "device":
            allowed = greenhouse_ids_for(session, p)
        else:  # a manager pushing readings by hand (e.g. a portable meter)
            farms = {f for f, r in p.roles.items() if r in ("manager", "owner")}
            allowed = set(session.scalars(select(Greenhouse.id).where(Greenhouse.farm_id.in_(farms))))
    result = ingest.ingest(
        session, [ingest.Reading(r.sensor, r.value, r.time) for r in body.readings], allowed_greenhouses=allowed,
    )
    session.commit()
    return schemas.IngestOut(accepted=result.accepted, duplicates=result.duplicates, rejected=result.rejected)


@router.post("/actuators/{key}/state")
def report_actuator_state(key: str, payload: dict, p: Principal = Auth, session: Session = SessionDep):
    """HTTP equivalent of the MQTT state topic, for controllers on HTTP gateways."""
    _require_device_writer(p)
    _device_actuator(session, p, key)
    automation.handle_actuator_state(session, key, payload)
    session.commit()
    return {"ok": True}


@router.get("/devices/{device_id}/commands")
def poll_commands(device_id: str, p: Principal = Auth, session: Session = SessionDep):
    """Controllers without MQTT poll this endpoint for pending valve commands."""
    _require_device_writer(p)
    if not p.is_admin:
        # The device must drive at least one actuator of a farm the key belongs to.
        actuators = session.scalars(select(Actuator).where(Actuator.device_id == device_id)).all()
        ok = any(
            (p.can_read(farm_id_of(session, a)) if p.kind == "device" else p.has_role(farm_id_of(session, a), "manager"))
            for a in actuators
        )
        if not ok:
            return []
    cmds = automation.pending_commands(session, device_id)
    session.commit()
    return [{"actuator": c.actuator_key, **c.payload} for c in cmds]
