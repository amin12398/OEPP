"""Root-zone water balance and irrigation recommendation (FAO-56 chapter 8).

Terminology (all depths in mm of water over the *wetted* soil surface):

* TAW  – total available water = 1000 · (θFC − θWP) · Zr
* RAW  – readily available water = p · TAW (depletion before the crop is stressed)
* Dr   – current root-zone depletion = 1000 · (θFC − θ) · Zr, from soil-moisture sensors

With drip irrigation only part of the soil surface is wetted (fraction ``fw``),
so the litres needed to refill the root zone are ``Dr · area · fw``, while the
crop draws ``ETc · area`` litres per day over the whole zone.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

from .crop import CropParams, adjusted_depletion_fraction, crop_coefficient, growth_stage, root_depth
from .et0 import greenhouse_et0, vapour_pressure_deficit

# Default irrigation trigger, as % of TAW depleted. Greenhouse drip works best
# with frequent, moderate doses that keep the root zone close to field
# capacity (tomato: soil tension −20 to −30 kPa), well before the FAO-56
# stress threshold RAW. Configurable per zone; always capped at RAW.
DEFAULT_TRIGGER_PCT = 20.0
# How long after an irrigation we refuse to recommend another one when the
# moisture sensors did not respond (avoids flooding a zone with a bad sensor).
MIN_INTERVAL_HOURS = 1.0


@dataclass
class ClimateSummary:
    """24-hour climate summary measured inside the greenhouse."""

    t_min: float
    t_max: float
    t_mean: float | None = None
    rh_mean: float | None = None


@dataclass
class ZoneInputs:
    crop: CropParams
    days_after_planting: int
    latitude_deg: float
    day_of_year: int
    et_factor: float
    area_m2: float
    wetted_fraction: float
    field_capacity: float  # volumetric fraction, e.g. 0.32
    wilting_point: float  # volumetric fraction, e.g. 0.14
    emitter_count: int
    emitter_flow_lph: float
    application_efficiency: float  # 0..1, ~0.9 for drip
    climate: ClimateSummary | None
    soil_moisture_pct: float | None = None  # volumetric %, mean of zone sensors
    soil_ec_ds_m: float | None = None
    water_ec_ds_m: float | None = None
    hours_since_last_irrigation: float | None = None
    moisture_rise_after_last_irrigation_pct: float | None = None
    last_irrigation_volume_l: float | None = None
    trigger_depletion_pct: float | None = None  # % of TAW; None → DEFAULT_TRIGGER_PCT
    max_pulse_min: float = 60.0  # longest single irrigation; larger doses are split into pulses
    outdoor_et0_mm: float | None = None  # weather-service ET0 outside the greenhouse (estimate)


@dataclass
class Recommendation:
    stage: str
    kc: float
    et0_mm: float
    etc_mm: float
    root_depth_m: float
    taw_mm: float
    raw_mm: float
    depletion_mm: float
    depletion_pct: float
    should_irrigate: bool
    urgency: str  # none | soon | now | critical
    net_mm: float
    leaching_fraction: float
    gross_mm: float
    total_volume_l: float  # to bring the root zone back to field capacity
    pulses: int  # number of irrigations the total is split into
    volume_l: float  # this (next) pulse
    duration_min: float  # this (next) pulse
    daily_requirement_l: float
    hours_until_irrigation: float | None
    confidence: str  # high | medium | low
    vpd_kpa: float | None = None
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Same messages as language-neutral {"code", "params"} entries, rendered in the reader's language by the API.
    reason_codes: list[dict] = field(default_factory=list)
    warning_codes: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def expected_moisture_rise_pct(
    volume_l: float, area_m2: float, wetted_fraction: float, root_depth_m: float, efficiency: float = 0.9
) -> float:
    """Rise in root-zone volumetric moisture (% points) that a volume of water should produce."""
    wetted_area = area_m2 * max(0.05, min(1.0, wetted_fraction))
    if wetted_area <= 0 or root_depth_m <= 0:
        return 0.0
    mm = volume_l * efficiency / wetted_area
    return mm / (root_depth_m * 1000) * 100


def leaching_requirement(water_ec: float | None, ec_threshold: float) -> float:
    """Leaching requirement, Rhoades (FAO-29): LR = ECw / (5·ECt − ECw).

    ECw is the irrigation-water EC and ECt the crop's salinity threshold. This
    is the form recommended for high-frequency (drip) irrigation. Capped at 30%.
    """
    if not water_ec or water_ec <= 0:
        return 0.0
    denom = 5 * ec_threshold - water_ec
    if denom <= 0:
        return 0.3
    return max(0.0, min(0.3, water_ec / denom))


def _rounded(params: dict) -> dict:
    return {k: round(v, 3) if isinstance(v, float) else v for k, v in params.items()}


def recommend(z: ZoneInputs) -> Recommendation:
    reasons: list[str] = []
    warnings: list[str] = []
    reason_codes: list[dict] = []
    warning_codes: list[dict] = []

    def reason(code: str, text: str, **params) -> None:
        reasons.append(text)
        reason_codes.append({"code": code, "params": _rounded(params)})

    def warn(code: str, text: str, **params) -> None:
        warnings.append(text)
        warning_codes.append({"code": code, "params": _rounded(params)})

    p = z.crop

    stage = growth_stage(p, z.days_after_planting)
    kc = crop_coefficient(p, z.days_after_planting)
    zr = root_depth(p, z.days_after_planting)

    vpd = None
    if z.climate is not None:
        et0 = greenhouse_et0(
            latitude_deg=z.latitude_deg,
            day_of_year=z.day_of_year,
            t_min=z.climate.t_min,
            t_max=z.climate.t_max,
            t_mean=z.climate.t_mean,
            et_factor=z.et_factor,
        )
        if z.climate.rh_mean is not None:
            t_ref = z.climate.t_mean if z.climate.t_mean is not None else (z.climate.t_min + z.climate.t_max) / 2
            vpd = vapour_pressure_deficit(t_ref, z.climate.rh_mean)
        reason(
            "climate_et0",
            f"Greenhouse air {z.climate.t_min:.1f}–{z.climate.t_max:.1f} °C over 24 h → ET0 {et0:.2f} mm/day.",
            t_min=z.climate.t_min, t_max=z.climate.t_max, et0=et0,
        )
    elif z.outdoor_et0_mm is not None:
        # No greenhouse sensor: outside ET0 from the weather service, reduced by the cover factor.
        et0 = z.outdoor_et0_mm * z.et_factor
        warn(
            "outdoor_et0",
            f"No greenhouse air temperature: ET0 estimated from outside weather ({z.outdoor_et0_mm:.2f} mm/day) "
            f"× greenhouse factor {z.et_factor:.2f} = {et0:.2f} mm/day.",
            outdoor=z.outdoor_et0_mm, factor=z.et_factor, et0=et0,
        )
    else:
        # No climate data: assume a moderate greenhouse demand and say so.
        et0 = 3.0 * z.et_factor / 0.7
        warn("no_climate", "No air temperature data in the last 24 h; ET0 estimated from a default value.")

    etc = et0 * kc
    reason(
        "crop_stage",
        f"Crop stage {stage.replace('_', ' ')} (day {z.days_after_planting}), Kc {kc:.2f} → ETc {etc:.2f} mm/day.",
        stage=stage, day=z.days_after_planting, kc=kc, etc=etc,
    )

    taw = 1000 * max(0.0, z.field_capacity - z.wilting_point) * zr
    p_adj = adjusted_depletion_fraction(p.depletion_fraction, etc)
    raw = p_adj * taw
    trigger_pct = z.trigger_depletion_pct if z.trigger_depletion_pct else DEFAULT_TRIGGER_PCT
    trigger = min(raw, trigger_pct / 100 * taw)

    fw = max(0.05, min(1.0, z.wetted_fraction))
    # depletion rate in the wetted root zone, mm/hour (daily ETc spread over 24 h)
    depletion_rate_mm_h = (etc / fw) / 24 if etc > 0 else 0.0

    confidence = "high"
    if z.soil_moisture_pct is not None:
        theta = z.soil_moisture_pct / 100
        depletion = max(0.0, 1000 * (z.field_capacity - theta) * zr)
        if theta > z.field_capacity + 0.02:
            warn(
                "above_fc",
                f"Soil moisture {z.soil_moisture_pct:.1f}% is above field capacity "
                f"({z.field_capacity * 100:.0f}%): risk of waterlogging and nutrient leaching.",
                moisture=z.soil_moisture_pct, fc=z.field_capacity * 100,
            )
        reason(
            "root_zone",
            f"Root zone at {z.soil_moisture_pct:.1f}% moisture (field capacity {z.field_capacity * 100:.0f}%, "
            f"wilting point {z.wilting_point * 100:.0f}%) → depletion {depletion:.1f} of {taw:.1f} mm available.",
            moisture=z.soil_moisture_pct, fc=z.field_capacity * 100, wp=z.wilting_point * 100,
            depletion=depletion, taw=taw,
        )
    else:
        confidence = "low"
        hours = z.hours_since_last_irrigation if z.hours_since_last_irrigation is not None else 24.0
        depletion = min(taw, depletion_rate_mm_h * hours)
        warn("no_moisture", "No recent soil-moisture reading: depletion estimated from ETc since the last irrigation.")

    if z.climate is None and confidence == "high":
        confidence = "medium"

    depletion = min(depletion, taw) if taw > 0 else depletion
    depletion_pct = 100 * depletion / taw if taw > 0 else 0.0

    if depletion >= raw:
        urgency = "critical"
        reason("stress", f"Depletion has passed the stress threshold (RAW {raw:.1f} mm): crop is water-stressed.",
               raw=raw)
    elif depletion >= trigger:
        urgency = "now"
        reason(
            "trigger_reached",
            f"Depletion reached the irrigation trigger ({trigger:.1f} mm, {100 * trigger / taw:.0f}% of available water): "
            "irrigate now.",
            trigger=trigger, trigger_pct=100 * trigger / taw,
        )
    else:
        urgency = "none"

    hours_until = None
    if urgency == "none" and depletion_rate_mm_h > 0:
        hours_until = (trigger - depletion) / depletion_rate_mm_h
        if hours_until <= 6:
            urgency = "soon"
        reason("hours_until", f"At the current demand the irrigation threshold is reached in about {hours_until:.1f} h.",
               hours=hours_until)

    # Guard against repeated irrigation when the sensors do not respond.
    if (
        urgency in ("now", "critical")
        and z.hours_since_last_irrigation is not None
        and z.hours_since_last_irrigation < MIN_INTERVAL_HOURS
    ):
        rise = z.moisture_rise_after_last_irrigation_pct
        expected = expected_moisture_rise_pct(
            z.last_irrigation_volume_l or 0.0, z.area_m2, z.wetted_fraction, zr, z.application_efficiency
        )
        # Only judge irrigations big enough to move the sensors noticeably.
        if rise is not None and expected >= 1.0 and rise < 0.3 * expected:
            warn(
                "hold_no_response",
                "Zone was irrigated less than an hour ago but soil moisture did not rise: "
                "check emitters, valve and sensor placement before irrigating again.",
            )
            urgency = "hold"

    should_irrigate = urgency in ("now", "critical")

    lr = leaching_requirement(z.water_ec_ds_m, p.ec_threshold_ds_m)
    if z.soil_ec_ds_m is not None and z.soil_ec_ds_m > p.ec_threshold_ds_m:
        loss = p.ec_slope_pct_per_ds_m * (z.soil_ec_ds_m - p.ec_threshold_ds_m)
        lr = max(lr, 0.2)
        warn(
            "ec_high",
            f"Root-zone EC {z.soil_ec_ds_m:.2f} dS/m exceeds the {p.name} threshold of "
            f"{p.ec_threshold_ds_m} dS/m (≈{min(loss, 100):.0f}% potential yield loss): "
            f"leaching fraction raised to {lr:.0%}.",
            ec=z.soil_ec_ds_m, crop=p.name, threshold=float(p.ec_threshold_ds_m), loss=float(min(loss, 100)),
            lr_pct=100 * lr,
        )
    if lr > 0:
        reason("leaching", f"Leaching fraction {lr:.0%} added to control salts.", lr_pct=100 * lr)

    eff = max(0.3, min(1.0, z.application_efficiency))
    net = depletion if should_irrigate else 0.0
    gross = net / (eff * (1 - lr)) if net > 0 else 0.0
    total_volume = gross * z.area_m2 * fw
    system_flow_lph = z.emitter_count * z.emitter_flow_lph
    total_duration = 60 * total_volume / system_flow_lph if system_flow_lph > 0 else 0.0
    max_pulse = max(5.0, z.max_pulse_min)
    pulses = max(1, math.ceil(total_duration / max_pulse - 1e-9)) if total_duration > 0 else 0
    duration = total_duration / pulses if pulses else 0.0
    volume = total_volume / pulses if pulses else 0.0
    daily_req = etc * z.area_m2 / (eff * (1 - lr)) if etc > 0 else 0.0

    if should_irrigate:
        reason(
            "apply",
            f"Apply {gross:.1f} mm ({total_volume:.0f} L) — about {total_duration:.0f} min at "
            f"{system_flow_lph:.0f} L/h system flow.",
            gross=gross, volume=total_volume, duration=total_duration, flow=float(system_flow_lph),
        )
        if pulses > 1:
            reason(
                "pulses",
                f"Split into {pulses} pulses of {duration:.0f} min ({volume:.0f} L) so water stays in the "
                "root zone instead of draining below it; the next pulse is proposed once this one has soaked in.",
                pulses=pulses, duration=duration, volume=volume,
            )
    if system_flow_lph <= 0:
        warn("no_emitter_flow", "Zone has no emitter flow configured: irrigation duration cannot be computed.")

    return Recommendation(
        stage=stage,
        kc=round(kc, 3),
        et0_mm=round(et0, 2),
        etc_mm=round(etc, 2),
        root_depth_m=round(zr, 3),
        taw_mm=round(taw, 1),
        raw_mm=round(raw, 1),
        depletion_mm=round(depletion, 1),
        depletion_pct=round(depletion_pct, 1),
        should_irrigate=should_irrigate,
        urgency=urgency,
        net_mm=round(net, 2),
        leaching_fraction=round(lr, 3),
        gross_mm=round(gross, 2),
        total_volume_l=round(total_volume, 1),
        pulses=pulses,
        volume_l=round(volume, 1),
        duration_min=round(duration, 1),
        daily_requirement_l=round(daily_req, 1),
        hours_until_irrigation=round(hours_until, 1) if hours_until is not None else None,
        confidence=confidence,
        vpd_kpa=round(vpd, 2) if vpd is not None else None,
        reasons=reasons,
        warnings=warnings,
        reason_codes=reason_codes,
        warning_codes=warning_codes,
    )
