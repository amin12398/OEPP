"""Recommendations, approvals, manual irrigation, events and schedules."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..models import IrrigationEvent, Recommendation, Schedule, Zone
from ..services import automation, recommendations
from .deps import SessionDep, Writer, get_or_404

router = APIRouter(prefix="/api")


@router.get("/zones/{zone_id}/recommendations", response_model=list[schemas.RecommendationOut])
def list_recommendations(zone_id: int, limit: int = 20, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    return session.scalars(
        select(Recommendation).where(Recommendation.zone_id == zone_id)
        .order_by(Recommendation.id.desc()).limit(min(limit, 200))
    ).all()


@router.post("/zones/{zone_id}/recommendations", response_model=schemas.RecommendationOut,
             status_code=201, dependencies=[Writer])
def compute_recommendation(zone_id: int, session: Session = SessionDep):
    zone = get_or_404(session, Zone, zone_id)
    try:
        rec = recommendations.compute(session, zone)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    session.commit()
    return rec


@router.post("/recommendations/{rec_id}/approve", response_model=schemas.IrrigationEventOut, dependencies=[Writer])
def approve_recommendation(rec_id: int, body: schemas.DecisionIn, session: Session = SessionDep):
    rec = get_or_404(session, Recommendation, rec_id)
    if rec.status != "pending":
        raise HTTPException(409, f"Recommendation is {rec.status}, only pending ones can be approved")
    zone = get_or_404(session, Zone, rec.zone_id)
    rec.status = "approved"
    rec.decided_at = utcnow()
    rec.decided_by = body.decided_by
    duration = body.duration_min or rec.duration_min
    volume = rec.volume_l if body.duration_min is None else None
    try:
        event = automation.start_irrigation(
            session, zone, duration_min=duration, source="recommendation",
            recommendation=rec, planned_volume_l=volume,
        )
    except automation.IrrigationError as e:
        session.rollback()
        raise HTTPException(409, str(e)) from None
    session.commit()
    return event


@router.post("/recommendations/{rec_id}/reject", response_model=schemas.RecommendationOut, dependencies=[Writer])
def reject_recommendation(rec_id: int, body: schemas.DecisionIn, session: Session = SessionDep):
    rec = get_or_404(session, Recommendation, rec_id)
    if rec.status != "pending":
        raise HTTPException(409, f"Recommendation is {rec.status}, only pending ones can be rejected")
    rec.status = "rejected"
    rec.decided_at = utcnow()
    rec.decided_by = body.decided_by
    session.commit()
    return rec


@router.post("/zones/{zone_id}/irrigate", response_model=schemas.IrrigationEventOut, dependencies=[Writer])
def irrigate_now(zone_id: int, body: schemas.ManualIrrigationIn, session: Session = SessionDep):
    zone = get_or_404(session, Zone, zone_id)
    try:
        event = automation.start_irrigation(session, zone, duration_min=body.duration_min, source="manual", note=body.note)
    except automation.IrrigationError as e:
        session.rollback()
        raise HTTPException(409, str(e)) from None
    session.commit()
    return event


@router.post("/zones/{zone_id}/stop", dependencies=[Writer])
def stop(zone_id: int, session: Session = SessionDep):
    zone = get_or_404(session, Zone, zone_id)
    try:
        event = automation.stop_irrigation(session, zone)
    except automation.IrrigationError as e:
        raise HTTPException(409, str(e)) from None
    session.commit()
    return {"ok": True, "event_id": event.id if event else None}


@router.get("/zones/{zone_id}/events", response_model=list[schemas.IrrigationEventOut])
def list_events(zone_id: int, limit: int = 50, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    return session.scalars(
        select(IrrigationEvent).where(IrrigationEvent.zone_id == zone_id)
        .order_by(IrrigationEvent.id.desc()).limit(min(limit, 500))
    ).all()


@router.get("/zones/{zone_id}/schedules", response_model=list[schemas.ScheduleOut])
def list_schedules(zone_id: int, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    return session.scalars(select(Schedule).where(Schedule.zone_id == zone_id).order_by(Schedule.start_time)).all()


@router.post("/zones/{zone_id}/schedules", response_model=schemas.ScheduleOut, status_code=201, dependencies=[Writer])
def create_schedule(zone_id: int, body: schemas.ScheduleIn, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    sched = Schedule(zone_id=zone_id, **body.model_dump())
    session.add(sched)
    session.commit()
    return sched


@router.put("/schedules/{schedule_id}", response_model=schemas.ScheduleOut, dependencies=[Writer])
def update_schedule(schedule_id: int, body: schemas.ScheduleIn, session: Session = SessionDep):
    sched = get_or_404(session, Schedule, schedule_id)
    for k, v in body.model_dump().items():
        setattr(sched, k, v)
    session.commit()
    return sched


@router.delete("/schedules/{schedule_id}", status_code=204, dependencies=[Writer])
def delete_schedule(schedule_id: int, session: Session = SessionDep):
    session.delete(get_or_404(session, Schedule, schedule_id))
    session.commit()
