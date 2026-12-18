"""Periodic cycle: recommendations, automatic irrigation, schedules and health checks."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import DeviceCommand, Greenhouse, Schedule, Zone
from . import automation, monitoring, notifications, recommendations, zone_state

log = logging.getLogger(__name__)

SCHEDULE_WINDOW_MIN = 15


def run_auto_mode(session: Session, zone: Zone, rec) -> None:
    if zone.automation_mode != "auto" or not rec.should_irrigate:
        return
    if zone.greenhouse.farm.paused_at is not None:  # emergency stop: nothing starts on its own
        return
    if rec.confidence != "high":  # automatic mode acts only on measured soil moisture and climate
        return
    if zone_state.active_irrigation(session, zone.id):
        return
    try:
        automation.start_irrigation(
            session, zone, duration_min=rec.duration_min, source="auto",
            recommendation=rec, planned_volume_l=rec.volume_l,
        )
        rec.decided_at = utcnow()
        rec.decided_by = "auto"
        log.info("auto irrigation zone=%s %.0f L %.1f min", zone.id, rec.volume_l, rec.duration_min)
    except automation.IrrigationError as e:
        d = rec.details or {}
        rec.details = {
            **d,
            "warnings": [*d.get("warnings", []), f"Auto mode: {e}"],
            "warning_codes": [*d.get("warning_codes", []), {"code": "auto_failed", "params": {"error": e.message()}}],
        }
        log.warning("auto irrigation refused zone=%s: %s", zone.id, e)


def run_schedules(session: Session, now: datetime | None = None) -> list[int]:
    """Start due schedules; skip them when the root zone is already at field capacity."""
    now = now or utcnow()
    started: list[int] = []
    for sched in session.scalars(select(Schedule).where(Schedule.enabled.is_(True))):
        zone = session.get(Zone, sched.zone_id)
        if zone.greenhouse.farm.paused_at is not None:
            continue
        tz = ZoneInfo(zone.greenhouse.farm.timezone or "UTC")
        local = now.astimezone(tz)
        if str(local.weekday()) not in sched.weekdays.split(",") or sched.last_run_on == local.date():
            continue
        hh, mm = map(int, sched.start_time.split(":"))
        start = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if not (start <= local < start + timedelta(minutes=SCHEDULE_WINDOW_MIN)):
            continue
        sched.last_run_on = local.date()
        moisture = zone_state.latest_zone_value(session, zone, "soil_moisture")
        if moisture is not None and moisture >= zone.field_capacity * 100 - 1:
            log.info("schedule %s skipped: zone %s already at field capacity (%.1f%%)", sched.id, zone.id, moisture)
            continue
        try:
            automation.start_irrigation(
                session, zone, duration_min=sched.duration_min, source="schedule",
                note=f"schedule {sched.start_time}",
            )
            started.append(zone.id)
        except automation.IrrigationError as e:
            log.warning("schedule %s not started: %s", sched.id, e)
    return started


def retry_undelivered(session: Session, max_age_min: int = 5) -> None:
    cutoff = utcnow() - timedelta(minutes=max_age_min)
    for cmd in session.scalars(
        select(DeviceCommand).where(DeviceCommand.delivered_at.is_(None), DeviceCommand.created_at >= cutoff)
    ):
        if automation.get_publisher().publish(cmd.topic, cmd.payload):
            cmd.delivered_at = utcnow()
            cmd.delivered_via = "mqtt"


def run_cycle(session: Session) -> dict:
    stats = {"zones": 0, "recommendations": 0, "alerts_checked": 0}
    automation.timeout_stale_requests(session)
    retry_undelivered(session)
    for zone in session.scalars(select(Zone).order_by(Zone.id)):
        stats["zones"] += 1
        if zone.crop_profile is not None:
            rec = recommendations.compute(session, zone)
            stats["recommendations"] += 1
            run_auto_mode(session, zone, rec)
            notifications.notify_approval(session, zone, rec)
        monitoring.check_zone_hydraulics(session, zone)
        monitoring.check_consumption(session, zone)
        monitoring.check_irrigation_responses(session, zone)
        monitoring.check_soil_moisture(session, zone)
    for gh in session.scalars(select(Greenhouse)):
        monitoring.check_sensors(session, gh.id)
        monitoring.check_climate(session, gh)
        stats["alerts_checked"] += 1
    stats["schedules_started"] = len(run_schedules(session))
    return stats
