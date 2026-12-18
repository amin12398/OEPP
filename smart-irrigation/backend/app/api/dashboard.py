"""Read models for the farmer dashboard: overview, time series, alerts, water analytics."""

from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..db import as_utc, utcnow
from ..intelligence.crop import growth_stage
from ..models import Actuator, Alert, Device, Farm, Greenhouse, IrrigationEvent, Recommendation, Sensor, Zone
from ..services import devices, recommendations, zone_state
from .deps import Principal, SessionDep, UserAuth, readable, writable, zone_ids_for
from .presenters import alert_out, recommendation_out

router = APIRouter(prefix="/api")

ZONE_METRICS = ("soil_moisture", "soil_temperature", "ec", "ph", "water_flow", "water_pressure")
GREENHOUSE_METRICS = ("air_temperature", "air_humidity")


def _rec_summary(rec: Recommendation | None) -> dict | None:
    if rec is None:
        return None
    d = rec.details or {}
    return {
        "id": rec.id,
        "created_at": as_utc(rec.created_at),
        "status": rec.status,
        "urgency": rec.urgency,
        "should_irrigate": rec.should_irrigate,
        "volume_l": rec.volume_l,
        "duration_min": rec.duration_min,
        "depletion_pct": rec.depletion_pct,
        "etc_mm": rec.etc_mm,
        "daily_requirement_l": rec.daily_requirement_l,
        "hours_until_irrigation": d.get("hours_until_irrigation"),
        "confidence": rec.confidence,
    }


def _greenhouse_latest(session: Session, gh: Greenhouse) -> dict:
    cutoff = utcnow() - timedelta(minutes=zone_state.FRESH_MINUTES)
    sensors = session.scalars(
        select(Sensor).where(
            Sensor.greenhouse_id == gh.id, Sensor.metric.in_(GREENHOUSE_METRICS), Sensor.active.is_(True)
        )
    ).all()
    out = {}
    for metric in GREENHOUSE_METRICS:
        vals = [
            s.last_value for s in sensors
            if s.metric == metric and s.last_value is not None
            and s.last_seen_at is not None and as_utc(s.last_seen_at) >= cutoff
        ]
        out[metric] = round(statistics.fmean(vals), 2) if vals else None
    return out


def zone_card(session: Session, zone: Zone, open_alerts: dict[int, int]) -> dict:
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    dap = zone_state.effective_dap(zone, utcnow().date())
    profile = zone.crop_profile
    stage = None
    if profile and dap is not None:
        stage = growth_stage(zone_state.crop_params(profile), dap)
    valve = session.scalars(select(Actuator).where(Actuator.zone_id == zone.id, Actuator.kind == "valve")).first()
    active = zone_state.active_irrigation(session, zone.id)
    return {
        "id": zone.id,
        "name": zone.name,
        "crop": profile.crop if profile else None,
        "variety": profile.variety if profile else None,
        "days_after_planting": dap,
        "stage": stage,
        "area_m2": zone.area_m2,
        "automation_mode": zone.automation_mode,
        "latest": {
            m: (round(v, 2) if (v := zone_state.latest_zone_value(session, zone, m)) is not None else None)
            for m in ZONE_METRICS
        },
        "field_capacity_pct": round(zone.field_capacity * 100, 1),
        "wilting_point_pct": round(zone.wilting_point * 100, 1),
        "valve_state": valve.state if valve else None,
        "active_event": schemas.IrrigationEventOut.model_validate(active).model_dump() if active else None,
        "water_today_l": round(zone_state.volume_since(session, zone.id, today), 1),
        "recommendation": _rec_summary(recommendations.latest(session, zone.id)),
        "open_alerts": open_alerts.get(zone.id, 0),
    }


def _alert_scope(q, session: Session, p: Principal):
    farms = p.farm_ids()
    if farms is None:
        return q
    gh_ids = select(Greenhouse.id).where(Greenhouse.farm_id.in_(farms or {-1}))
    return q.where(Alert.greenhouse_id.in_(gh_ids))


@router.get("/overview")
def overview(p: Principal = UserAuth, session: Session = SessionDep):
    open_alerts = dict(session.execute(
        _alert_scope(select(Alert.zone_id, func.count()), session, p)
        .where(Alert.resolved_at.is_(None)).group_by(Alert.zone_id)
    ).all())
    fq = select(Farm).options(selectinload(Farm.greenhouses).selectinload(Greenhouse.zones)).order_by(Farm.id)
    farm_ids = p.farm_ids()
    if farm_ids is not None:
        fq = fq.where(Farm.id.in_(farm_ids or {-1}))
    farms = session.scalars(fq).all()
    result = []
    for farm in farms:
        result.append({
            "id": farm.id,
            "name": farm.name,
            "region": farm.region,
            "role": "owner" if p.is_admin else p.roles.get(farm.id, "viewer"),
            "water_source": farm.water_source,
            "paused_at": as_utc(farm.paused_at) if farm.paused_at else None,
            "paused_by": farm.paused_by,
            "devices": _device_counts(session, farm.id),
            "greenhouses": [
                {
                    "id": gh.id,
                    "name": gh.name,
                    "area_m2": gh.area_m2,
                    "air_temp_band": _band(gh),
                    "latest": _greenhouse_latest(session, gh),
                    "zones": [zone_card(session, z, open_alerts) for z in sorted(gh.zones, key=lambda z: z.id)],
                }
                for gh in sorted(farm.greenhouses, key=lambda g: g.id)
            ],
        })
    return {
        "generated_at": utcnow(),
        "open_alerts": sum(open_alerts.values()),
        "critical_alerts": session.scalar(
            _alert_scope(select(func.count()).select_from(Alert), session, p)
            .where(Alert.resolved_at.is_(None), Alert.severity == "critical")
        ),
        "farms": result,
    }


def _band(gh: Greenhouse) -> dict | None:
    if gh.air_temp_min_c is None and gh.air_temp_max_c is None:
        return None
    return {"min_c": gh.air_temp_min_c, "max_c": gh.air_temp_max_c}


def _device_counts(session: Session, farm_id: int) -> dict:
    devs = session.scalars(select(Device).where(Device.farm_id == farm_id)).all()
    online = sum(1 for d in devs if devices.is_online(d.last_seen_at))
    return {"total": len(devs), "online": online, "offline": len(devs) - online}


@router.get("/greenhouses/{gh_id}/summary")
def greenhouse_summary(gh_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    """Greenhouse dashboard: climate against its band, every zone, and the state of each sensor."""
    gh = readable(session, p, Greenhouse, gh_id)
    open_alerts = dict(session.execute(
        select(Alert.zone_id, func.count()).where(Alert.resolved_at.is_(None), Alert.greenhouse_id == gh.id)
        .group_by(Alert.zone_id)
    ).all())
    now = utcnow()
    sensors = session.scalars(select(Sensor).where(Sensor.greenhouse_id == gh.id).order_by(Sensor.key)).all()
    zone_names = {z.id: z.name for z in gh.zones}
    farm = gh.farm
    return {
        "id": gh.id,
        "name": gh.name,
        "farm": {"id": farm.id, "name": farm.name, "paused_at": as_utc(farm.paused_at) if farm.paused_at else None},
        "role": "owner" if p.is_admin else p.roles.get(farm.id, "viewer"),
        "area_m2": gh.area_m2,
        "cover_type": gh.cover_type,
        "et_factor": gh.et_factor,
        "water_ec_ds_m": gh.water_ec_ds_m,
        "air_temp_band": _band(gh),
        "latest": _greenhouse_latest(session, gh),
        "open_alerts": sum(open_alerts.values()),
        "zones": [zone_card(session, z, open_alerts) for z in sorted(gh.zones, key=lambda z: z.id)],
        "sensors": [
            {
                "id": s.id, "key": s.key, "metric": s.metric, "unit": s.unit, "zone_id": s.zone_id,
                "zone": zone_names.get(s.zone_id), "device_id": s.device_id, "depth_cm": s.depth_cm,
                "position": s.position, "active": s.active, "last_value": s.last_value,
                "last_seen_at": as_utc(s.last_seen_at) if s.last_seen_at else None,
                "stale": s.last_seen_at is None
                or as_utc(s.last_seen_at) < now - timedelta(minutes=devices.OFFLINE_AFTER_MIN),
                "calibrated": s.cal_gain is not None or s.cal_offset is not None,
            }
            for s in sensors
        ],
    }


@router.get("/zones/{zone_id}/summary")
def zone_summary(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    zone = readable(session, p, Zone, zone_id)
    open_alerts = dict(session.execute(
        select(Alert.zone_id, func.count()).where(Alert.resolved_at.is_(None), Alert.zone_id == zone_id)
        .group_by(Alert.zone_id)
    ).all())
    card = zone_card(session, zone, open_alerts)
    card["greenhouse"] = {"id": zone.greenhouse.id, "name": zone.greenhouse.name, "latest": _greenhouse_latest(session, zone.greenhouse)}
    farm_id = zone.greenhouse.farm_id
    card["role"] = "owner" if p.is_admin else p.roles.get(farm_id, "viewer")
    rec = recommendations.latest(session, zone_id)
    card["recommendation_detail"] = recommendation_out(rec, p.language) if rec else None
    return card


@router.get("/timeseries", response_model=list[schemas.Point])
def timeseries(
    metric: schemas.Metric,
    zone_id: int | None = None,
    greenhouse_id: int | None = None,
    hours: float = Query(24, gt=0, le=24 * 90),
    bucket_min: int = Query(10, ge=1, le=24 * 60),
    p: Principal = UserAuth,
    session: Session = SessionDep,
):
    if (zone_id is None) == (greenhouse_id is None):
        raise HTTPException(422, "Give exactly one of zone_id or greenhouse_id")
    if zone_id is not None:
        readable(session, p, Zone, zone_id)
    else:
        readable(session, p, Greenhouse, greenhouse_id)
    since = utcnow() - timedelta(hours=hours)
    rows = zone_state.readings(session, metric=metric, since=since, zone_id=zone_id, greenhouse_id=greenhouse_id)
    buckets: dict = defaultdict(list)
    size = bucket_min * 60
    for r in rows:
        ts = as_utc(r.time).timestamp()
        buckets[int(ts // size) * size].append(r.value)
    return [
        schemas.Point(
            t=datetime.fromtimestamp(k, tz=timezone.utc),
            v=round(statistics.fmean(v), 3), min=round(min(v), 3), max=round(max(v), 3),
        )
        for k, v in sorted(buckets.items())
    ]


@router.get("/alerts", response_model=list[schemas.AlertOut])
def list_alerts(
    status: str = Query("open", pattern="^(open|resolved|all)$"),
    zone_id: int | None = None,
    limit: int = Query(100, le=1000),
    p: Principal = UserAuth,
    session: Session = SessionDep,
):
    q = _alert_scope(select(Alert), session, p)
    if status == "open":
        q = q.where(Alert.resolved_at.is_(None))
    elif status == "resolved":
        q = q.where(Alert.resolved_at.is_not(None))
    if zone_id is not None:
        q = q.where(Alert.zone_id == zone_id)
    alerts = session.scalars(q.order_by(Alert.created_at.desc()).limit(limit)).all()
    return [alert_out(a, p.language) for a in alerts]


@router.post("/alerts/{alert_id}/acknowledge", response_model=schemas.AlertOut)
def acknowledge(alert_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    alert = writable(session, p, Alert, alert_id, role="viewer")
    alert.acknowledged_at = alert.acknowledged_at or utcnow()
    session.commit()
    return alert_out(alert, p.language)


@router.post("/alerts/{alert_id}/resolve", response_model=schemas.AlertOut)
def resolve(alert_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    alert = writable(session, p, Alert, alert_id)
    alert.resolved_at = alert.resolved_at or utcnow()
    session.commit()
    return alert_out(alert, p.language)


@router.get("/analytics/water")
def water_analytics(days: int = Query(14, ge=1, le=365), zone_id: int | None = None, p: Principal = UserAuth,
                    session: Session = SessionDep):
    return water_rows(session, p, days, zone_id)


def water_rows(session: Session, p: Principal, days: int, zone_id: int | None = None) -> dict:
    """Daily applied volume vs. estimated crop requirement per zone (UTC days)."""
    since = (utcnow() - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    allowed = zone_ids_for(session, p)
    eq = select(IrrigationEvent).where(
        IrrigationEvent.requested_at >= since, IrrigationEvent.status.in_(("completed", "running"))
    )
    rq = select(Recommendation).where(Recommendation.created_at >= since)
    if zone_id is not None:
        eq = eq.where(IrrigationEvent.zone_id == zone_id)
        rq = rq.where(Recommendation.zone_id == zone_id)
    if allowed is not None:
        eq = eq.where(IrrigationEvent.zone_id.in_(allowed or {-1}))
        rq = rq.where(Recommendation.zone_id.in_(allowed or {-1}))

    applied: dict = defaultdict(float)
    events: dict = defaultdict(int)
    for e in session.scalars(eq):
        key = (as_utc(e.requested_at).date().isoformat(), e.zone_id)
        applied[key] += e.actual_volume_l if e.actual_volume_l is not None else (e.planned_volume_l or 0)
        events[key] += 1
    required: dict = defaultdict(list)
    for r in session.scalars(rq):
        required[(as_utc(r.created_at).date().isoformat(), r.zone_id)].append(r.daily_requirement_l)

    zones = {z.id: z.name for z in session.scalars(select(Zone))}
    rows = []
    for key in sorted(set(applied) | set(required)):
        day, zid = key
        req = statistics.fmean(required[key]) if required.get(key) else None
        vol = round(applied.get(key, 0.0), 1)
        rows.append({
            "date": day,
            "zone_id": zid,
            "zone": zones.get(zid),
            "applied_l": vol,
            "required_l": round(req, 1) if req is not None else None,
            "irrigations": events.get(key, 0),
            # share of the crop requirement that was applied (>100% = over-irrigation)
            "coverage_pct": round(100 * vol / req, 1) if req else None,
        })
    total_applied = sum(r["applied_l"] for r in rows)
    total_required = sum(r["required_l"] or 0 for r in rows)
    return {
        "days": days,
        "rows": rows,
        "total_applied_l": round(total_applied, 1),
        "total_required_l": round(total_required, 1),
        "excess_l": round(total_applied - total_required, 1),
    }
