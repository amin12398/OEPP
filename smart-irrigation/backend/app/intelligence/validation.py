"""Plausibility checks for incoming sensor readings."""

from __future__ import annotations

# metric -> (unit, physically plausible min, max)
METRICS: dict[str, tuple[str, float, float]] = {
    "soil_moisture": ("%", 0.0, 100.0),  # volumetric water content
    "soil_temperature": ("°C", -10.0, 60.0),
    "air_temperature": ("°C", -10.0, 60.0),
    "air_humidity": ("%", 0.0, 100.0),
    "ec": ("dS/m", 0.0, 20.0),
    "water_flow": ("L/min", 0.0, 1000.0),
    "water_pressure": ("bar", 0.0, 16.0),
    "ph": ("pH", 0.0, 14.0),  # nutrient solution or drainage
}


def unit_for(metric: str) -> str:
    return METRICS[metric][0]


def validate(metric: str, value: float) -> str | None:
    """Return a reason string if the value is rejected, else None."""
    if metric not in METRICS:
        return f"unknown metric '{metric}'"
    if value is None or value != value:  # NaN
        return "missing value"
    _, lo, hi = METRICS[metric]
    if value < lo or value > hi:
        return f"{value} outside plausible range [{lo}, {hi}] for {metric}"
    return None
