"""Sensors, actuators and HTTP ingestion (for gateways that do not speak MQTT)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..intelligence.validation import unit_for
from ..models import Actuator, Greenhouse, Sensor, Zone
from ..services import automation, ingest
from .deps import SessionDep, Writer, get_or_404

router = APIRouter(prefix="/api")


@router.get("/sensors", response_model=list[schemas.SensorOut])
def list_sensors(zone_id: int | None = None, greenhouse_id: int | None = None, session: Session = SessionDep):
    q = select(Sensor).order_by(Sensor.id)
    if zone_id is not None:
        q = q.where(Sensor.zone_id == zone_id)
    if greenhouse_id is not None:
        q = q.where(Sensor.greenhouse_id == greenhouse_id)
    return session.scalars(q).all()


@router.post("/sensors", response_model=schemas.SensorOut, status_code=201, dependencies=[Writer])
def create_sensor(body: schemas.SensorIn, session: Session = SessionDep):
    get_or_404(session, Greenhouse, body.greenhouse_id)
    if body.zone_id is not None:
        zone = get_or_404(session, Zone, body.zone_id)
        if zone.greenhouse_id != body.greenhouse_id:
            raise HTTPException(422, "Zone does not belong to this greenhouse")
    sensor = Sensor(**body.model_dump(), unit=unit_for(body.metric))
    session.add(sensor)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Sensor key '{body.key}' already exists") from None
    return sensor


@router.get("/actuators", response_model=list[schemas.ActuatorOut])
def list_actuators(zone_id: int | None = None, session: Session = SessionDep):
    q = select(Actuator).order_by(Actuator.id)
    if zone_id is not None:
        q = q.where(Actuator.zone_id == zone_id)
    return session.scalars(q).all()


@router.post("/actuators", response_model=schemas.ActuatorOut, status_code=201, dependencies=[Writer])
def create_actuator(body: schemas.ActuatorIn, session: Session = SessionDep):
    if body.zone_id is not None:
        get_or_404(session, Zone, body.zone_id)
    actuator = Actuator(**body.model_dump())
    session.add(actuator)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Actuator key '{body.key}' already exists") from None
    return actuator


@router.post("/ingest", response_model=schemas.IngestOut, dependencies=[Writer])
def ingest_readings(body: schemas.IngestIn, session: Session = SessionDep):
    result = ingest.ingest(session, [ingest.Reading(r.sensor, r.value, r.time) for r in body.readings])
    session.commit()
    return schemas.IngestOut(accepted=result.accepted, duplicates=result.duplicates, rejected=result.rejected)


@router.post("/actuators/{key}/state", dependencies=[Writer])
def report_actuator_state(key: str, payload: dict, session: Session = SessionDep):
    """HTTP equivalent of the MQTT state topic, for controllers on HTTP gateways."""
    automation.handle_actuator_state(session, key, payload)
    session.commit()
    return {"ok": True}


@router.get("/devices/{device_id}/commands", dependencies=[Writer])
def poll_commands(device_id: str, session: Session = SessionDep):
    """Controllers without MQTT poll this endpoint for pending valve commands."""
    cmds = automation.pending_commands(session, device_id)
    session.commit()
    return [{"actuator": c.actuator_key, **c.payload} for c in cmds]
