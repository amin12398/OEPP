"""Reference evapotranspiration (ET0) for greenhouse crops.

The greenhouses we target are equipped with air temperature and humidity
sensors but rarely with a pyranometer or anemometer, so the full FAO-56
Penman-Monteith equation cannot be fed directly. We therefore use:

* Hargreaves-Samani (FAO-56 eq. 52), which only needs daily Tmin / Tmax and
  the extraterrestrial radiation Ra computed from latitude and day of year;
* a greenhouse factor that scales outdoor ET0 down to the indoor value. The
  plastic cover cuts solar radiation and the still air reduces the
  aerodynamic term; published Mediterranean greenhouse studies place the
  indoor/outdoor ratio between ~0.6 and ~0.8. The factor is stored per
  greenhouse (``Greenhouse.et_factor``) so it can be calibrated against
  drainage or weighing-lysimeter measurements.

When solar radiation *is* measured inside the greenhouse, the simplified
radiation model (Baille et al., used widely in Almería-type greenhouses) is
more accurate and is provided as ``et0_radiation``.

All results are in mm/day.
"""

from __future__ import annotations

import math

SOLAR_CONSTANT = 0.0820  # MJ m-2 min-1
LAMBDA = 2.45  # latent heat of vaporisation, MJ kg-1


def extraterrestrial_radiation(latitude_deg: float, day_of_year: int) -> float:
    """Daily extraterrestrial radiation Ra in MJ m-2 day-1 (FAO-56 eq. 21)."""
    phi = math.radians(latitude_deg)
    dr = 1 + 0.033 * math.cos(2 * math.pi * day_of_year / 365)
    delta = 0.409 * math.sin(2 * math.pi * day_of_year / 365 - 1.39)
    ws_arg = -math.tan(phi) * math.tan(delta)
    ws_arg = max(-1.0, min(1.0, ws_arg))  # polar day / night guard
    ws = math.acos(ws_arg)
    return (
        (24 * 60 / math.pi)
        * SOLAR_CONSTANT
        * dr
        * (ws * math.sin(phi) * math.sin(delta) + math.cos(phi) * math.cos(delta) * math.sin(ws))
    )


def et0_hargreaves(t_min: float, t_max: float, ra_mj: float, t_mean: float | None = None) -> float:
    """Outdoor-equivalent ET0 (mm/day) from Hargreaves-Samani (FAO-56 eq. 52)."""
    if t_max < t_min:
        t_min, t_max = t_max, t_min
    if t_mean is None:
        t_mean = (t_min + t_max) / 2
    ra_mm = ra_mj / LAMBDA  # convert to equivalent evaporation
    return max(0.0, 0.0023 * (t_mean + 17.8) * math.sqrt(t_max - t_min) * ra_mm)


def et0_radiation(rs_inside_mj: float, vpd_kpa: float, a: float = 0.66, b: float = 0.21) -> float:
    """Simplified greenhouse radiation model: ET0 = A·Rs/λ + B·VPD.

    Default coefficients (A=0.66, B=0.21 mm/kPa/day) are typical values for
    tomato in unheated plastic greenhouses; pass calibrated ones if known.
    """
    return max(0.0, a * rs_inside_mj / LAMBDA + b * vpd_kpa)


def saturation_vapour_pressure(t_c: float) -> float:
    """es(T) in kPa (FAO-56 eq. 11)."""
    return 0.6108 * math.exp(17.27 * t_c / (t_c + 237.3))


def vapour_pressure_deficit(t_c: float, rh_pct: float) -> float:
    """VPD in kPa from air temperature and relative humidity."""
    rh = max(0.0, min(100.0, rh_pct))
    return saturation_vapour_pressure(t_c) * (1 - rh / 100)


def greenhouse_et0(
    *,
    latitude_deg: float,
    day_of_year: int,
    t_min: float,
    t_max: float,
    t_mean: float | None,
    et_factor: float,
) -> float:
    """Indoor ET0 (mm/day) from greenhouse air temperatures."""
    ra = extraterrestrial_radiation(latitude_deg, day_of_year)
    return et0_hargreaves(t_min, t_max, ra, t_mean) * et_factor
