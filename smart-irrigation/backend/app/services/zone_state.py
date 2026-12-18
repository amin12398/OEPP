"""Read the current state of a zone from the database and build engine inputs."""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..intelligence.crop import CropParams, representative_day
from ..intelligence.water_balance import ClimateSummary, ZoneInputs
from ..models import CropProfile, IrrigationEvent, Measurement, Sensor, Zone

FRESH_MINUTES = 60  # a soil reading older than this is not used for decisions


def crop_params(profile: CropProfile) -> CropParams:
    return CropParams(
        name=profile.crop,
        kc_ini=profile.kc_ini, kc_mid=profile.kc_mid, kc_end=profile.kc_end,
        stage_ini_days=profile.stage_ini_days, stage_dev_days=profile.stage_dev_days,
        stage_mid_days=profile.stage_mid_days, stage_late_days=profile.stage_late_days,
        root_depth_min_m=profile.root_depth_min_m, root_depth_max_m=profile.root_depth_max_m,
        depletion_fraction=profile.depletion_fraction,
        ec_threshold_ds_m=profile.ec_threshold_ds_m, ec_slope_pct_per_ds_m=profile.ec_slope_pct_per_ds_m,
    )


def readings(
    session: Session,
    *,
    metric: str,
    since: datetime,
    until: datetime | None = None,
    zone_id: int | None = None,
    greenhouse_id: int | None = None,
) -> list[Measurement]:
    q = select(Measurement).where(Measurement.metric == metric, Measurement.time >= since)
    if until is not None:
        q = q.where(Measurement.time <= until)
    if zone_id is not None:
        q = q.where(Measurement.zone_id == zone_id)
    if greenhouse_id is not None:
        q = q.where(Measurement.greenhouse_id == greenhouse_id)
    return list(session.scalars(q.order_by(Measurement.time)))


def latest_zone_value(session: Session, zone: Zone, metric: str, max_age_min: int = FRESH_MINUTES) -> float | None:
    """Mean of the latest reading of each active sensor of this metric in the zone."""
    cutoff = utcnow() - timedelta(minutes=max_age_min)
    values = [
        s.last_value
        for s in session.scalars(
            select(Sensor).where(Sensor.zone_id == zone.id, Sensor.metric == metric, Sensor.active.is_(True))
        )
        if s.last_value is not None and s.last_seen_at is not None and as_utc(s.last_seen_at) >= cutoff
    ]
    return statistics.fmean(values) if values else None


def zone_value_at(session: Session, zone_id: int, metric: str, at: datetime, window_min: int = 15) -> float | None:
    """Mean reading for a metric in a ±window around a moment (e.g. before/after an irrigation)."""
    rows = readings(
        session, metric=metric, zone_id=zone_id,
        since=at - timedelta(minutes=window_min), until=at + timedelta(minutes=window_min),
    )
    return statistics.fmean(r.value for r in rows) if rows else None


def climate_summary(session: Session, zone: Zone, hours: int = 24) -> ClimateSummary | None:
    since = utcnow() - timedelta(hours=hours)
    gh = zone.greenhouse_id
    temps = [r.value for r in readings(session, metric="air_temperature", since=since, greenhouse_id=gh)]
    if len(temps) < 3:
        return None
    hums = [r.value for r in readings(session, metric="air_humidity", since=since, greenhouse_id=gh)]
    return ClimateSummary(
        t_min=min(temps),
        t_max=max(temps),
        t_mean=statistics.fmean(temps),
        rh_mean=statistics.fmean(hums) if hums else None,
    )


def last_completed_irrigation(session: Session, zone_id: int) -> IrrigationEvent | None:
    return session.scalars(
        select(IrrigationEvent)
        .where(IrrigationEvent.zone_id == zone_id, IrrigationEvent.status == "completed")
        .order_by(IrrigationEvent.ended_at.desc())
    ).first()


def active_irrigation(session: Session, zone_id: int) -> IrrigationEvent | None:
    return session.scalars(
        select(IrrigationEvent).where(
            IrrigationEvent.zone_id == zone_id, IrrigationEvent.status.in_(("requested", "running"))
        )
    ).first()


def volume_since(session: Session, zone_id: int, since: datetime) -> float:
    total = session.scalar(
        select(func.coalesce(func.sum(func.coalesce(IrrigationEvent.actual_volume_l, IrrigationEvent.planned_volume_l, 0.0)), 0.0))
        .where(
            IrrigationEvent.zone_id == zone_id,
            IrrigationEvent.status.in_(("completed", "running")),
            IrrigationEvent.requested_at >= since,
        )
    )
    return float(total or 0.0)


def effective_dap(zone: Zone, today) -> int | None:
    """Days after planting used for Kc and roots: the calendar, or the stage set by hand."""
    if zone.stage_override and zone.crop_profile is not None:
        return representative_day(crop_params(zone.crop_profile), zone.stage_override)
    return (today - zone.planting_date).days if zone.planting_date else None


def build_inputs(session: Session, zone: Zone, now: datetime | None = None) -> ZoneInputs:
    if zone.crop_profile is None:
        raise ValueError(f"Zone {zone.id} has no crop profile")
    now = now or utcnow()
    gh = zone.greenhouse
    farm = gh.farm
    dap = effective_dap(zone, now.date()) or 0

    last = last_completed_irrigation(session, zone.id)
    hours_since = None
    rise = None
    last_volume = None
    if last and last.ended_at:
        last_volume = last.actual_volume_l if last.actual_volume_l is not None else last.planned_volume_l
        hours_since = (now - as_utc(last.ended_at)).total_seconds() / 3600
        if last.moisture_before is not None:
            current = latest_zone_value(session, zone, "soil_moisture")
            after = last.moisture_after if last.moisture_after is not None else current
            if after is not None:
                rise = after - last.moisture_before

    return ZoneInputs(
        crop=crop_params(zone.crop_profile),
        days_after_planting=dap,
        latitude_deg=farm.latitude,
        day_of_year=now.timetuple().tm_yday,
        et_factor=gh.et_factor,
        area_m2=zone.area_m2,
        wetted_fraction=zone.wetted_fraction,
        field_capacity=zone.field_capacity,
        wilting_point=zone.wilting_point,
        emitter_count=zone.emitter_count,
        emitter_flow_lph=zone.emitter_flow_lph,
        application_efficiency=zone.application_efficiency,
        climate=climate_summary(session, zone),
        soil_moisture_pct=latest_zone_value(session, zone, "soil_moisture"),
        soil_ec_ds_m=latest_zone_value(session, zone, "ec"),
        water_ec_ds_m=gh.water_ec_ds_m,
        hours_since_last_irrigation=hours_since,
        moisture_rise_after_last_irrigation_pct=rise,
        last_irrigation_volume_l=last_volume,
        trigger_depletion_pct=zone.trigger_depletion_pct,
        max_pulse_min=zone.max_pulse_min,
        outdoor_et0_mm=_outdoor_et0(session, farm.id, now),
    )


def _outdoor_et0(session: Session, farm_id: int, now: datetime) -> float | None:
    from . import weather  # local import: weather imports models only, but keep zone_state light

    return weather.outdoor_et0(session, farm_id, now.date())
