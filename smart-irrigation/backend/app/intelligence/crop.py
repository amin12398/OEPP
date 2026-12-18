"""Crop coefficients, growth stages and root depth (FAO-56 dual-stage approach).

The crop curve is split into four stages (initial, development, mid-season,
late season). Kc is constant during the initial and mid stages and varies
linearly during development and late season (FAO-56 fig. 25). Root depth
grows linearly from Zr_min at planting to Zr_max at the end of the
development stage.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CropParams:
    name: str
    kc_ini: float
    kc_mid: float
    kc_end: float
    stage_ini_days: int
    stage_dev_days: int
    stage_mid_days: int
    stage_late_days: int
    root_depth_min_m: float
    root_depth_max_m: float
    depletion_fraction: float  # p: fraction of TAW that can be depleted without stress
    ec_threshold_ds_m: float  # soil-solution EC above which yield declines (Maas-Hoffman)
    ec_slope_pct_per_ds_m: float  # yield loss per dS/m above threshold

    @property
    def season_days(self) -> int:
        return self.stage_ini_days + self.stage_dev_days + self.stage_mid_days + self.stage_late_days


# Default parameters for greenhouse crops grown in the Souss-Massa region.
# Kc and p from FAO-56 tables 12 and 22 (adjusted for greenhouse conditions:
# no wind, high humidity → no climatic Kc correction). Stage lengths are
# typical for autumn-planted crops under plastic in southern Morocco, and
# salinity thresholds come from FAO-29 / Maas & Hoffman (1977). Maximum root
# depths are the *effective* depths under drip in greenhouses (most water
# uptake happens in the top 30–40 cm), shallower than FAO-56 field values.
DEFAULT_CROPS: dict[str, CropParams] = {
    "tomato": CropParams(
        name="tomato",
        kc_ini=0.6, kc_mid=1.15, kc_end=0.8,
        stage_ini_days=30, stage_dev_days=40, stage_mid_days=110, stage_late_days=40,
        root_depth_min_m=0.15, root_depth_max_m=0.4,
        depletion_fraction=0.4,
        ec_threshold_ds_m=2.5, ec_slope_pct_per_ds_m=9.9,
    ),
    "cucumber": CropParams(
        name="cucumber",
        kc_ini=0.6, kc_mid=1.0, kc_end=0.75,
        stage_ini_days=20, stage_dev_days=30, stage_mid_days=60, stage_late_days=20,
        root_depth_min_m=0.15, root_depth_max_m=0.35,
        depletion_fraction=0.5,
        ec_threshold_ds_m=2.5, ec_slope_pct_per_ds_m=13.0,
    ),
    "pepper": CropParams(
        name="pepper",
        kc_ini=0.6, kc_mid=1.05, kc_end=0.9,
        stage_ini_days=30, stage_dev_days=40, stage_mid_days=110, stage_late_days=30,
        root_depth_min_m=0.15, root_depth_max_m=0.35,
        depletion_fraction=0.3,
        ec_threshold_ds_m=1.5, ec_slope_pct_per_ds_m=14.0,
    ),
    # Day-neutral strawberry under tunnels, planted in October and picked until May.
    "strawberry": CropParams(
        name="strawberry",
        kc_ini=0.4, kc_mid=0.85, kc_end=0.75,
        stage_ini_days=30, stage_dev_days=45, stage_mid_days=110, stage_late_days=45,
        root_depth_min_m=0.1, root_depth_max_m=0.25,
        depletion_fraction=0.2,
        ec_threshold_ds_m=1.0, ec_slope_pct_per_ds_m=33.0,
    ),
}


def growth_stage(params: CropParams, days_after_planting: int) -> str:
    d = max(0, days_after_planting)
    if d < params.stage_ini_days:
        return "initial"
    d -= params.stage_ini_days
    if d < params.stage_dev_days:
        return "development"
    d -= params.stage_dev_days
    if d < params.stage_mid_days:
        return "mid_season"
    d -= params.stage_mid_days
    if d < params.stage_late_days:
        return "late_season"
    return "harvest_complete"


STAGE_OVERRIDES = ("initial", "development", "mid_season", "late_season")


def representative_day(params: CropParams, stage: str) -> int:
    """A day after planting inside `stage`, used when the farm manager sets the stage by hand."""
    ini, dev, mid, late = params.stage_ini_days, params.stage_dev_days, params.stage_mid_days, params.stage_late_days
    return {
        "initial": ini // 2,
        "development": ini + dev // 2,
        "mid_season": ini + dev + mid // 2,
        "late_season": ini + dev + mid + late // 2,
    }[stage]


def crop_coefficient(params: CropParams, days_after_planting: int) -> float:
    """Kc for a given day after planting (FAO-56 eq. 66)."""
    d = max(0, days_after_planting)
    ini, dev, mid, late = (
        params.stage_ini_days, params.stage_dev_days, params.stage_mid_days, params.stage_late_days,
    )
    if d < ini:
        return params.kc_ini
    if d < ini + dev:
        frac = (d - ini) / dev
        return params.kc_ini + frac * (params.kc_mid - params.kc_ini)
    if d < ini + dev + mid:
        return params.kc_mid
    if d < ini + dev + mid + late:
        frac = (d - ini - dev - mid) / late
        return params.kc_mid + frac * (params.kc_end - params.kc_mid)
    return params.kc_end


def root_depth(params: CropParams, days_after_planting: int) -> float:
    """Effective root depth Zr (m), growing until end of development stage."""
    d = max(0, days_after_planting)
    full = params.stage_ini_days + params.stage_dev_days
    if d >= full:
        return params.root_depth_max_m
    return params.root_depth_min_m + (params.root_depth_max_m - params.root_depth_min_m) * d / full


def adjusted_depletion_fraction(p_table: float, etc_mm_day: float) -> float:
    """FAO-56 eq. (p adjusted for evaporative demand), bounded to [0.1, 0.8]."""
    return max(0.1, min(0.8, p_table + 0.04 * (5 - etc_mm_day)))
