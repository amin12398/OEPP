"""CSV exports for certification audits (e.g. water-use records) and farm records."""

from __future__ import annotations

import csv
import io
from datetime import timedelta

from fastapi import APIRouter, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..models import Greenhouse, IrrigationEvent, Zone
from .dashboard import water_rows
from .deps import Principal, SessionDep, UserAuth, zone_ids_for

router = APIRouter(prefix="/api/exports")


def _csv(name: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    buf.write("\ufeff")  # BOM: Excel then opens UTF-8 (accents, Arabic) correctly
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(
        buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _iso(dt) -> str:
    return as_utc(dt).isoformat(timespec="seconds") if dt else ""


@router.get("/irrigation.csv")
def irrigation_events(days: int = Query(30, ge=1, le=730), p: Principal = UserAuth, session: Session = SessionDep):
    """Every irrigation of the period, with who or what triggered it and the measured volume."""
    since = utcnow() - timedelta(days=days)
    q = (
        select(IrrigationEvent, Zone, Greenhouse)
        .join(Zone, IrrigationEvent.zone_id == Zone.id)
        .join(Greenhouse, Zone.greenhouse_id == Greenhouse.id)
        .where(IrrigationEvent.requested_at >= since)
        .order_by(IrrigationEvent.requested_at)
    )
    allowed = zone_ids_for(session, p)
    if allowed is not None:
        q = q.where(IrrigationEvent.zone_id.in_(allowed or {-1}))
    rows = [
        [
            e.id, gh.name, z.name, z.area_m2, e.source, e.status, _iso(e.requested_at), _iso(e.started_at),
            _iso(e.ended_at), e.planned_duration_min, e.planned_volume_l or "", e.actual_volume_l or "",
            round(e.actual_volume_l / z.area_m2, 2) if e.actual_volume_l and z.area_m2 else "",
            e.moisture_before if e.moisture_before is not None else "",
            e.moisture_after if e.moisture_after is not None else "", e.note or "",
        ]
        for e, z, gh in session.execute(q).all()
    ]
    header = [
        "event_id", "greenhouse", "zone", "zone_area_m2", "source", "status", "requested_at_utc", "started_at_utc",
        "ended_at_utc", "planned_duration_min", "planned_volume_l", "measured_volume_l", "measured_depth_mm",
        "soil_moisture_before_pct", "soil_moisture_after_pct", "note",
    ]
    return _csv(f"irrigation-{utcnow():%Y%m%d}.csv", header, rows)


@router.get("/water.csv")
def water_balance(days: int = Query(30, ge=1, le=730), p: Principal = UserAuth, session: Session = SessionDep):
    """Water applied per zone and day against the crop requirement estimated by the engine."""
    data = water_rows(session, p, days)
    rows = [
        [r["date"], r["zone"], r["irrigations"], r["applied_l"], r["required_l"] if r["required_l"] is not None else "",
         r["coverage_pct"] if r["coverage_pct"] is not None else ""]
        for r in data["rows"]
    ]
    header = ["date_utc", "zone", "irrigations", "applied_l", "crop_requirement_l", "requirement_covered_pct"]
    return _csv(f"water-{utcnow():%Y%m%d}.csv", header, rows)
