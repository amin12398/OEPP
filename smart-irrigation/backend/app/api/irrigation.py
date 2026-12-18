"""Recommendations, approvals, manual irrigation, events and schedules."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..models import IrrigationEvent, Recommendation, Schedule, Zone
from ..services import audit, automation, recommendations
from .deps import Principal, SessionDep, UserAuth, client_ip, readable, writable
from .presenters import irrigation_error, recommendation_out

router = APIRouter(prefix="/api")


@router.get("/zones/{zone_id}/recommendations", response_model=list[schemas.RecommendationOut])
def list_recommendations(zone_id: int, limit: int = 20, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    recs = session.scalars(
        select(Recommendation).where(Recommendation.zone_id == zone_id)
        .order_by(Recommendation.id.desc()).limit(min(limit, 200))
    ).all()
    return [recommendation_out(r, p.language) for r in recs]


@router.post("/zones/{zone_id}/recommendations", response_model=schemas.RecommendationOut, status_code=201)
def compute_recommendation(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    zone = writable(session, p, Zone, zone_id)
    try:
        rec = recommendations.compute(session, zone)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    session.commit()
    return recommendation_out(rec, p.language)


@router.post("/recommendations/{rec_id}/approve", response_model=schemas.IrrigationEventOut)
def approve_recommendation(rec_id: int, body: schemas.DecisionIn, request: Request, p: Principal = UserAuth,
                           session: Session = SessionDep):
    rec = writable(session, p, Recommendation, rec_id)
    if rec.status != "pending":
        raise HTTPException(409, f"Recommendation is {rec.status}, only pending ones can be approved")
    zone = session.get(Zone, rec.zone_id)
    rec.status = "approved"
    rec.decided_at = utcnow()
    rec.decided_by = p.name
    duration = body.duration_min or rec.duration_min
    volume = rec.volume_l if body.duration_min is None else None
    if body.duration_min is not None and abs(body.duration_min - rec.duration_min) > 0.05:
        rec.approved_duration_min = body.duration_min
        rec.rejection_reason = body.reason  # e.g. too_much / too_little
    rec.feedback = body.feedback
    try:
        event = automation.start_irrigation(
            session, zone, duration_min=duration, source="recommendation",
            recommendation=rec, planned_volume_l=volume,
        )
    except automation.IrrigationError as e:
        session.rollback()
        raise irrigation_error(e, p.language) from None
    audit.record(session, p, "recommendation.approve", farm_id=zone.greenhouse.farm_id, obj=rec,
                 details={"duration_min": duration, "proposed_min": rec.duration_min, "event_id": event.id},
                 ip=client_ip(request))
    session.commit()
    return event


@router.post("/recommendations/{rec_id}/reject", response_model=schemas.RecommendationOut)
def reject_recommendation(rec_id: int, body: schemas.DecisionIn, request: Request, p: Principal = UserAuth,
                          session: Session = SessionDep):
    rec = writable(session, p, Recommendation, rec_id)
    if rec.status != "pending":
        raise HTTPException(409, f"Recommendation is {rec.status}, only pending ones can be rejected")
    rec.status = "rejected"
    rec.decided_at = utcnow()
    rec.decided_by = p.name
    rec.rejection_reason = body.reason or "other"
    rec.feedback = body.feedback
    zone = session.get(Zone, rec.zone_id)
    audit.record(session, p, "recommendation.reject", farm_id=zone.greenhouse.farm_id, obj=rec,
                 details={"reason": rec.rejection_reason, "feedback": body.feedback}, ip=client_ip(request))
    session.commit()
    return recommendation_out(rec, p.language)


@router.post("/zones/{zone_id}/irrigate", response_model=schemas.IrrigationEventOut)
def irrigate_now(zone_id: int, body: schemas.ManualIrrigationIn, request: Request, p: Principal = UserAuth,
                 session: Session = SessionDep):
    zone = writable(session, p, Zone, zone_id)
    note = body.note or f"by {p.name}"
    try:
        event = automation.start_irrigation(session, zone, duration_min=body.duration_min, source="manual", note=note)
    except automation.IrrigationError as e:
        session.rollback()
        raise irrigation_error(e, p.language) from None
    audit.record(session, p, "irrigation.manual", farm_id=zone.greenhouse.farm_id, obj=event,
                 details={"zone_id": zone.id, "duration_min": body.duration_min}, ip=client_ip(request))
    session.commit()
    return event


@router.post("/zones/{zone_id}/stop")
def stop(zone_id: int, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    zone = writable(session, p, Zone, zone_id)
    try:
        event = automation.stop_irrigation(session, zone, reason=f"stopped by {p.name}")
    except automation.IrrigationError as e:
        raise irrigation_error(e, p.language) from None
    audit.record(session, p, "irrigation.stop", farm_id=zone.greenhouse.farm_id, obj=zone,
                 details={"event_id": event.id if event else None}, ip=client_ip(request))
    session.commit()
    return {"ok": True, "event_id": event.id if event else None}


@router.get("/zones/{zone_id}/events", response_model=list[schemas.IrrigationEventOut])
def list_events(zone_id: int, limit: int = 50, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    return session.scalars(
        select(IrrigationEvent).where(IrrigationEvent.zone_id == zone_id)
        .order_by(IrrigationEvent.id.desc()).limit(min(limit, 500))
    ).all()


@router.get("/zones/{zone_id}/schedules", response_model=list[schemas.ScheduleOut])
def list_schedules(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    return session.scalars(select(Schedule).where(Schedule.zone_id == zone_id).order_by(Schedule.start_time)).all()


@router.post("/zones/{zone_id}/schedules", response_model=schemas.ScheduleOut, status_code=201)
def create_schedule(zone_id: int, body: schemas.ScheduleIn, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Zone, zone_id)
    sched = Schedule(zone_id=zone_id, **body.model_dump())
    session.add(sched)
    session.commit()
    return sched


@router.put("/schedules/{schedule_id}", response_model=schemas.ScheduleOut)
def update_schedule(schedule_id: int, body: schemas.ScheduleIn, p: Principal = UserAuth,
                    session: Session = SessionDep):
    sched = writable(session, p, Schedule, schedule_id)
    for k, v in body.model_dump().items():
        setattr(sched, k, v)
    session.commit()
    return sched


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    session.delete(writable(session, p, Schedule, schedule_id))
    session.commit()
