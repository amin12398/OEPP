"""Irrigation analytics: water use per day, zone comparison, short-term forecast, recommendation history.

Every figure says how it was obtained:

* ``measured``   — from a flow meter (``actual_volume_l`` of an irrigation);
* ``calculated`` — derived from configuration (planned volume = emitters × flow × time);
* ``estimated``  — from a model (FAO-56 ETc, weather-service ET0, a recent average).

The forecast is a water-balance projection, not a learned model: no
prediction is claimed beyond what the inputs support.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..intelligence.crop import crop_coefficient, growth_stage
from ..models import IrrigationEvent, Recommendation, Zone
from . import weather, zone_state


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def completed_events(session: Session, zone_ids: list[int], since: datetime, until: datetime | None = None):
    q = select(IrrigationEvent).where(
        IrrigationEvent.zone_id.in_(zone_ids), IrrigationEvent.status == "completed",
        IrrigationEvent.requested_at >= since,
    )
    if until is not None:
        q = q.where(IrrigationEvent.requested_at < until)
    return list(session.scalars(q.order_by(IrrigationEvent.requested_at)))


def event_volume(ev: IrrigationEvent) -> tuple[float, str]:
    if ev.actual_volume_l is not None:
        return ev.actual_volume_l, "measured"
    return ev.planned_volume_l or 0.0, "calculated"


def daily_water(session: Session, zone_ids: list[int], days: int = 14, today: date | None = None) -> dict:
    """Litres per zone and day over the last ``days`` days (today included)."""
    today = today or utcnow().date()
    start = today - timedelta(days=days - 1)
    series = {zid: {(start + timedelta(days=i)).isoformat(): 0.0 for i in range(days)} for zid in zone_ids}
    measured = calculated = 0.0
    for ev in completed_events(session, zone_ids, _day_start(start)):
        vol, kind = event_volume(ev)
        key = as_utc(ev.requested_at).date().isoformat()
        if key in series[ev.zone_id]:
            series[ev.zone_id][key] += vol
            if kind == "measured":
                measured += vol
            else:
                calculated += vol
    total = measured + calculated
    return {
        "days": [(start + timedelta(days=i)).isoformat() for i in range(days)],
        "zones": {zid: [round(v, 1) for v in s.values()] for zid, s in series.items()},
        "measured_share_pct": round(100 * measured / total, 1) if total else None,
    }


def trend_l_per_day(values: list[float]) -> float | None:
    """Least-squares slope of daily litres (L/day per day); None with fewer than 4 days of water."""
    if sum(1 for v in values if v > 0) < 4:
        return None
    n = len(values)
    xs = range(n)
    mx, my = (n - 1) / 2, statistics.fmean(values)
    den = sum((x - mx) ** 2 for x in xs)
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, values)) / den, 2) if den else None


def frequency(events: list[IrrigationEvent]) -> dict:
    starts = [as_utc(e.started_at or e.requested_at) for e in events]
    gaps = [(b - a).total_seconds() / 3600 for a, b in zip(starts, starts[1:])]
    durations = [
        (as_utc(e.ended_at) - as_utc(e.started_at)).total_seconds() / 60
        for e in events if e.started_at and e.ended_at
    ]
    return {
        "events": len(events),
        "mean_interval_h": round(statistics.fmean(gaps), 1) if gaps else None,
        "mean_duration_min": round(statistics.fmean(durations), 1) if durations else None,
    }


def zone_comparison(session: Session, zones: list[Zone], days: int = 14, today: date | None = None) -> list[dict]:
    """Water per m² and per plant, frequency and moisture, side by side. Zones differ in crop and stage:
    compare like with like before drawing conclusions."""
    today = today or utcnow().date()
    ids = [z.id for z in zones]
    water = daily_water(session, ids, days, today)
    since = _day_start(today - timedelta(days=days - 1))
    events = completed_events(session, ids, since)
    by_zone: dict[int, list] = defaultdict(list)
    for ev in events:
        by_zone[ev.zone_id].append(ev)
    rows = []
    for z in zones:
        total = sum(water["zones"][z.id])
        per_day = total / days
        dap = zone_state.effective_dap(z, today)
        stage = growth_stage(zone_state.crop_params(z.crop_profile), dap) if z.crop_profile and dap is not None else None
        rec = session.scalars(
            select(Recommendation).where(Recommendation.zone_id == z.id).order_by(Recommendation.created_at.desc())
        ).first()
        rows.append({
            "zone_id": z.id,
            "zone": z.name,
            "greenhouse": z.greenhouse.name,
            "crop": z.crop_profile.crop if z.crop_profile else None,
            "stage": stage,
            "area_m2": z.area_m2,
            "plant_count": z.plant_count or None,
            "total_l": round(total, 1),
            "l_per_day": round(per_day, 1),
            "l_per_m2_day": round(per_day / z.area_m2, 2) if z.area_m2 else None,
            "l_per_plant_day": round(per_day / z.plant_count, 3) if z.plant_count else None,
            "trend_l_per_day2": trend_l_per_day(water["zones"][z.id]),
            "soil_moisture_pct": zone_state.latest_zone_value(session, z, "soil_moisture"),
            "requirement_l_day": rec.daily_requirement_l if rec else None,
            **frequency(by_zone[z.id]),
        })
    return rows


def forecast(session: Session, zone: Zone, days: int = 3, today: date | None = None) -> dict:
    """Projected daily water demand for the next days and time to the next irrigation (estimates)."""
    today = today or utcnow().date()
    rec = session.scalars(
        select(Recommendation).where(Recommendation.zone_id == zone.id).order_by(Recommendation.created_at.desc())
    ).first()
    out: dict = {
        "zone_id": zone.id,
        "kind": "estimated",
        "method": None,
        "days": [],
        "hours_until_irrigation": None,
        "urgency": rec.urgency if rec else None,
        "limitations": [],
    }
    if rec is None or zone.crop_profile is None:
        out["limitations"].append("no_recommendation")
        return out
    out["hours_until_irrigation"] = (rec.details or {}).get("hours_until_irrigation")
    params = zone_state.crop_params(zone.crop_profile)
    dap0 = zone_state.effective_dap(zone, today)
    farm_id = zone.greenhouse.farm_id
    et_factor = zone.greenhouse.et_factor
    fc_days = weather.days(session, farm_id, today + timedelta(days=1), today + timedelta(days=days))
    # Scale the engine's latest daily requirement by the change in crop demand (keeps efficiency and leaching).
    litres_per_mm = rec.daily_requirement_l / rec.etc_mm if rec.etc_mm > 0 else None
    if fc_days and litres_per_mm is not None and all(d.et0_mm is not None for d in fc_days):
        out["method"] = "weather_forecast"
        for d in fc_days:
            dap = (dap0 + (d.day - today).days) if dap0 is not None else 0
            kc = crop_coefficient(params, dap) if not zone.stage_override else (rec.details or {}).get("kc", 1.0)
            etc = kc * d.et0_mm * et_factor
            out["days"].append({
                "day": d.day.isoformat(), "et0_outside_mm": d.et0_mm, "kc": round(kc, 2),
                "etc_mm": round(etc, 2), "requirement_l": round(etc * litres_per_mm, 1),
                "t_max_c": d.t_max_c,
            })
    else:
        out["method"] = "recent_requirement"
        out["limitations"].append("no_weather_forecast")
        for i in range(1, days + 1):
            out["days"].append({
                "day": (today + timedelta(days=i)).isoformat(), "et0_outside_mm": None, "kc": None,
                "etc_mm": rec.etc_mm, "requirement_l": rec.daily_requirement_l, "t_max_c": None,
            })
    if rec.confidence != "high":
        out["limitations"].append(f"confidence_{rec.confidence}")
    out["total_l"] = round(sum(d["requirement_l"] for d in out["days"]), 1)
    return out


def recommendation_history(session: Session, zone_ids: list[int], days: int = 30, limit: int = 200) -> dict:
    since = utcnow() - timedelta(days=days)
    recs = list(session.scalars(
        select(Recommendation).where(Recommendation.zone_id.in_(zone_ids), Recommendation.created_at >= since)
        .order_by(Recommendation.created_at.desc())
    ))
    actionable = [r for r in recs if r.status != "info"]
    status_counts = Counter(r.status for r in actionable)
    decided = status_counts["approved"] + status_counts["executed"] + status_counts["rejected"]
    accepted = status_counts["approved"] + status_counts["executed"]
    adjusted = sum(1 for r in actionable if r.approved_duration_min is not None)
    return {
        "days": days,
        "total": len(actionable),
        "by_status": dict(status_counts),
        "acceptance_pct": round(100 * accepted / decided, 1) if decided else None,
        "adjusted": adjusted,
        "rejection_reasons": dict(Counter(r.rejection_reason or "unspecified"
                                          for r in actionable if r.status == "rejected")),
        "items": [
            {
                "id": r.id, "zone_id": r.zone_id, "created_at": as_utc(r.created_at).isoformat(),
                "urgency": r.urgency, "volume_l": r.volume_l, "duration_min": r.duration_min,
                "confidence": r.confidence, "status": r.status, "decided_by": r.decided_by,
                "decided_at": as_utc(r.decided_at).isoformat() if r.decided_at else None,
                "rejection_reason": r.rejection_reason, "feedback": r.feedback,
                "approved_duration_min": r.approved_duration_min,
            }
            for r in actionable[:limit]
        ],
    }
