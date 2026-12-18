"""Applies the anomaly rules to live data and takes safety actions."""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..intelligence import anomalies
from ..intelligence.crop import adjusted_depletion_fraction, root_depth
from ..intelligence.water_balance import expected_moisture_rise_pct
from ..models import Actuator, Alert, Greenhouse, IrrigationEvent, Measurement, Sensor, Zone
from . import automation, zone_state
from .alerts import auto_resolve, raise_alert
from .recommendations import latest as latest_recommendation

log = logging.getLogger(__name__)

HYDRAULIC_KINDS = {"leak", "high_flow", "blocked_emitters", "low_flow", "low_pressure", "high_pressure"}
SAFETY_STOP_KINDS = {"high_flow", "high_pressure"}
WINDOW_MIN = 10


def check_zone_hydraulics(session: Session, zone: Zone) -> list[anomalies.Finding]:
    valve = session.scalars(select(Actuator).where(Actuator.zone_id == zone.id, Actuator.kind == "valve")).first()
    if valve is None:
        return []
    since = utcnow() - timedelta(minutes=WINDOW_MIN)
    flow = [r.value for r in zone_state.readings(session, metric="water_flow", zone_id=zone.id, since=since)]
    pressure = [r.value for r in zone_state.readings(session, metric="water_pressure", zone_id=zone.id, since=since)]
    if not flow and not pressure:
        return []
    changed = as_utc(valve.state_changed_at)
    minutes_since = (utcnow() - changed).total_seconds() / 60 if changed else None
    findings = anomalies.check_hydraulics(anomalies.HydraulicWindow(
        valve_open=valve.state == "open",
        minutes_since_valve_change=minutes_since,
        flow_lpm=flow,
        pressure_bar=pressure,
        expected_flow_lpm=zone.emitter_count * zone.emitter_flow_lph / 60,
        pressure_min_bar=zone.pressure_min_bar,
        pressure_max_bar=zone.pressure_max_bar,
    ))
    for f in findings:
        alert = raise_alert(session, f, greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
        if f.kind in SAFETY_STOP_KINDS and valve.state == "open" and zone.automation_mode != "manual":
            automation.stop_irrigation(session, zone, reason=f"safety stop: {f.kind}")
            alert.details = {**(alert.details or {}), "safety_stop": True}
            alert.message += " Irrigation was stopped automatically."
            log.warning("safety stop on zone %s: %s", zone.id, f.kind)
    auto_resolve(session, zone_id=zone.id, kinds=HYDRAULIC_KINDS, still_active={f.kind for f in findings})
    return findings


def check_consumption(session: Session, zone: Zone) -> list[anomalies.Finding]:
    rec = latest_recommendation(session, zone.id)
    if rec is None:
        return []
    midnight = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    findings = anomalies.check_consumption(zone_state.volume_since(session, zone.id, midnight), rec.daily_requirement_l)
    for f in findings:
        raise_alert(session, f, greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
    return findings


def check_irrigation_responses(session: Session, zone: Zone, settle_min: int = 30) -> list[anomalies.Finding]:
    """For irrigations finished ≥30 min ago, record moisture after and check the soil responded."""
    cutoff = utcnow() - timedelta(minutes=settle_min)
    findings: list[anomalies.Finding] = []
    events = session.scalars(
        select(IrrigationEvent).where(
            IrrigationEvent.zone_id == zone.id,
            IrrigationEvent.status == "completed",
            IrrigationEvent.moisture_after.is_(None),
            IrrigationEvent.ended_at <= cutoff,
            IrrigationEvent.ended_at >= cutoff - timedelta(hours=6),
        )
    )
    for e in events:
        e.moisture_after = zone_state.latest_zone_value(session, zone, "soil_moisture")
        volume = e.actual_volume_l or e.planned_volume_l or 0
        zr = 0.3
        if zone.crop_profile and zone.planting_date:
            zr = root_depth(zone_state.crop_params(zone.crop_profile), (as_utc(e.ended_at).date() - zone.planting_date).days)
        expected = expected_moisture_rise_pct(volume, zone.area_m2, zone.wetted_fraction, zr, zone.application_efficiency)
        found = anomalies.check_irrigation_response(volume, e.moisture_before, e.moisture_after, expected)
        for f in found:
            f.details["event_id"] = e.id
            raise_alert(session, f, greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
        findings.extend(found)
    return findings


def check_sensors(session: Session, greenhouse_id: int, hours: int = 2) -> list[anomalies.Finding]:
    since = utcnow() - timedelta(hours=hours)
    offline_cutoff = utcnow() - timedelta(minutes=30)
    findings: list[anomalies.Finding] = []
    for s in session.scalars(select(Sensor).where(Sensor.greenhouse_id == greenhouse_id, Sensor.active.is_(True))):
        if s.metric in ("water_flow",):  # flow is legitimately constant (0) for hours
            continue
        values = [r.value for r in session.scalars(
            select(Measurement).where(Measurement.sensor_id == s.id, Measurement.time >= since)
            .order_by(Measurement.time)
        )]
        found = anomalies.check_sensor_flatline(s.key, values)
        if s.last_seen_at is not None and as_utc(s.last_seen_at) < offline_cutoff:
            found.append(anomalies.Finding(
                "sensor_offline", "warning",
                f"Sensor {s.key} has not reported since {as_utc(s.last_seen_at):%Y-%m-%d %H:%M} UTC.",
                {"last_seen_at": as_utc(s.last_seen_at).isoformat(), "sensor": s.key,
                 "since": f"{as_utc(s.last_seen_at):%Y-%m-%d %H:%M}"},
            ))
        for f in found:
            raise_alert(session, f, greenhouse_id=greenhouse_id, zone_id=s.zone_id, sensor_id=s.id)
        active = {f.kind for f in found}
        for alert in session.scalars(select(Alert).where(
            Alert.sensor_id == s.id, Alert.kind.in_(("sensor_stuck", "sensor_offline")), Alert.resolved_at.is_(None)
        )):
            if alert.kind not in active:
                alert.resolved_at = utcnow()
        findings.extend(found)
    return findings


# ---- climate and soil-moisture bands -------------------------------------------

BAND_READINGS = 3  # a band alert needs this many consecutive readings outside the band (no single spike)
CLIMATE_KINDS = {"air_temperature_high", "air_temperature_low"}
SOIL_KINDS = {"soil_moisture_low", "soil_moisture_high"}


def _sustained(values: list[float], outside) -> bool:
    return len(values) >= BAND_READINGS and all(outside(v) for v in values[-BAND_READINGS:])


def check_climate(session: Session, gh: Greenhouse, minutes: int = 30) -> list[anomalies.Finding]:
    """Air temperature outside the band the agronomist set for the greenhouse (no band → no alert)."""
    findings: list[anomalies.Finding] = []
    since = utcnow() - timedelta(minutes=minutes)
    has_band = gh.air_temp_max_c is not None or gh.air_temp_min_c is not None
    temps = [
        r.value for r in zone_state.readings(session, metric="air_temperature", since=since, greenhouse_id=gh.id)
    ] if has_band else []
    if gh.air_temp_max_c is not None and _sustained(temps, lambda v: v > gh.air_temp_max_c):
        findings.append(anomalies.Finding(
            "air_temperature_high", "warning",
            f"Air temperature {temps[-1]:.1f} °C is above the {gh.air_temp_max_c:.1f} °C limit.",
            {"value": temps[-1], "limit": gh.air_temp_max_c, "minutes": float(minutes)},
        ))
    if gh.air_temp_min_c is not None and _sustained(temps, lambda v: v < gh.air_temp_min_c):
        findings.append(anomalies.Finding(
            "air_temperature_low", "warning",
            f"Air temperature {temps[-1]:.1f} °C is below the {gh.air_temp_min_c:.1f} °C limit.",
            {"value": temps[-1], "limit": gh.air_temp_min_c, "minutes": float(minutes)},
        ))
    for f in findings:
        raise_alert(session, f, greenhouse_id=gh.id)
    active = {f.kind for f in findings}
    for alert in session.scalars(select(Alert).where(
        Alert.greenhouse_id == gh.id, Alert.zone_id.is_(None), Alert.kind.in_(CLIMATE_KINDS), Alert.resolved_at.is_(None)
    )):
        if alert.kind not in active:
            alert.resolved_at = utcnow()
            alert.details = {**(alert.details or {}), "auto_resolved": True}
    return findings


def soil_band(zone: Zone, etc_mm_day: float | None = None) -> tuple[float, float] | None:
    """(stress threshold, field capacity) in % volumetric, from the zone's own soil and crop settings."""
    if zone.crop_profile is None:
        return None
    params = zone_state.crop_params(zone.crop_profile)
    p = adjusted_depletion_fraction(params.depletion_fraction, etc_mm_day if etc_mm_day is not None else 5.0)
    fc, wp = zone.field_capacity * 100, zone.wilting_point * 100
    return fc - p * (fc - wp), fc


def check_soil_moisture(session: Session, zone: Zone, minutes: int = 60) -> list[anomalies.Finding]:
    """Zone moisture (mean of its probes) below the stress threshold or above field capacity, sustained."""
    rec = latest_recommendation(session, zone.id)
    band = soil_band(zone, rec.etc_mm if rec else None)
    if band is None:
        return []
    low, high = band
    since = utcnow() - timedelta(minutes=minutes)
    by_time: dict = {}
    for r in zone_state.readings(session, metric="soil_moisture", zone_id=zone.id, since=since):
        by_time.setdefault(r.time, []).append(r.value)
    means = [sum(v) / len(v) for _, v in sorted(by_time.items())]
    findings: list[anomalies.Finding] = []
    if _sustained(means, lambda v: v < low):
        findings.append(anomalies.Finding(
            "soil_moisture_low", "critical",
            f"Root-zone moisture {means[-1]:.1f}% is below the stress threshold {low:.1f}%.",
            {"value": means[-1], "limit": round(low, 1)},
        ))
    elif _sustained(means, lambda v: v > high + 1):
        findings.append(anomalies.Finding(
            "soil_moisture_high", "warning",
            f"Root-zone moisture {means[-1]:.1f}% stays above field capacity {high:.1f}%.",
            {"value": means[-1], "limit": round(high, 1)},
        ))
    for f in findings:
        raise_alert(session, f, greenhouse_id=zone.greenhouse_id, zone_id=zone.id)
    auto_resolve(session, zone_id=zone.id, kinds=SOIL_KINDS, still_active={f.kind for f in findings}, quiet_minutes=0)
    return findings
