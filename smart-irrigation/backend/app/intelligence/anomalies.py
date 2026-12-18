"""Rule-based detection of irrigation problems.

Each check is a pure function over recent measurements, so it can be unit
tested and later replaced by (or combined with) a learned model. Thresholds
are deliberately conservative: a false alarm costs a farmer a walk to the
greenhouse, a missed leak costs water and crop.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

LEAK_FLOW_LPM = 0.5  # flow seen with every valve of the line closed
HIGH_FLOW_RATIO = 1.3  # flow above expected → burst pipe / missing emitter
LOW_FLOW_RATIO = 0.6  # flow below expected with normal pressure → clogged emitters
EXCESS_CONSUMPTION_RATIO = 1.5  # daily volume vs daily requirement
MIN_READINGS = 3  # sustained condition, not a single spike


@dataclass
class Finding:
    kind: str
    severity: str  # info | warning | critical
    message: str
    details: dict = field(default_factory=dict)


@dataclass
class HydraulicWindow:
    """Last few minutes of hydraulic readings for one irrigation zone."""

    valve_open: bool
    minutes_since_valve_change: float | None
    flow_lpm: list[float]
    pressure_bar: list[float]
    expected_flow_lpm: float
    pressure_min_bar: float
    pressure_max_bar: float


def _sustained(values: list[float], predicate) -> bool:
    return len(values) >= MIN_READINGS and all(predicate(v) for v in values[-MIN_READINGS:])


def check_hydraulics(w: HydraulicWindow) -> list[Finding]:
    findings: list[Finding] = []
    # Ignore the first two minutes after a valve change: lines fill and drain.
    settling = w.minutes_since_valve_change is not None and w.minutes_since_valve_change < 2
    if settling:
        return findings

    flows = w.flow_lpm
    mean_flow = statistics.fmean(flows[-MIN_READINGS:]) if len(flows) >= MIN_READINGS else None

    if not w.valve_open:
        if _sustained(flows, lambda v: v > LEAK_FLOW_LPM):
            findings.append(Finding(
                "leak", "critical",
                f"Water is flowing ({mean_flow:.1f} L/min) while the zone valve is closed: "
                "probable leak or valve that does not close.",
                {"flow_lpm": round(mean_flow, 2)},
            ))
    elif w.expected_flow_lpm > 0 and mean_flow is not None:
        ratio = mean_flow / w.expected_flow_lpm
        if _sustained(flows, lambda v: v > HIGH_FLOW_RATIO * w.expected_flow_lpm):
            findings.append(Finding(
                "high_flow", "critical",
                f"Flow {mean_flow:.1f} L/min is {ratio:.0%} of the expected {w.expected_flow_lpm:.1f} L/min: "
                "possible burst pipe, disconnected lateral or missing emitters.",
                {"flow_lpm": round(mean_flow, 2), "expected_lpm": round(w.expected_flow_lpm, 2),
                 "ratio_pct": round(100 * ratio, 1)},
            ))
        elif _sustained(flows, lambda v: v < LOW_FLOW_RATIO * w.expected_flow_lpm):
            pressures = w.pressure_bar[-MIN_READINGS:]
            pressure_ok_or_high = bool(pressures) and statistics.fmean(pressures) >= w.pressure_min_bar
            if pressure_ok_or_high:
                findings.append(Finding(
                    "blocked_emitters", "warning",
                    f"Flow {mean_flow:.1f} L/min is only {ratio:.0%} of expected with normal pressure: "
                    "emitters or filters are probably clogged.",
                    {"flow_lpm": round(mean_flow, 2), "expected_lpm": round(w.expected_flow_lpm, 2),
                     "ratio_pct": round(100 * ratio, 1)},
                ))
            else:
                findings.append(Finding(
                    "low_flow", "warning",
                    f"Flow {mean_flow:.1f} L/min is only {ratio:.0%} of expected and pressure is low: "
                    "check the pump, main filter and supply.",
                    {"flow_lpm": round(mean_flow, 2), "expected_lpm": round(w.expected_flow_lpm, 2),
                     "ratio_pct": round(100 * ratio, 1)},
                ))

    if w.valve_open:
        p = w.pressure_bar
        if _sustained(p, lambda v: v < w.pressure_min_bar):
            findings.append(Finding(
                "low_pressure", "warning",
                f"Line pressure {statistics.fmean(p[-MIN_READINGS:]):.2f} bar is below the "
                f"{w.pressure_min_bar:.2f} bar minimum: uneven distribution between emitters.",
                {"pressure_bar": round(statistics.fmean(p[-MIN_READINGS:]), 2), "min_bar": w.pressure_min_bar},
            ))
        elif _sustained(p, lambda v: v > w.pressure_max_bar):
            findings.append(Finding(
                "high_pressure", "critical",
                f"Line pressure {statistics.fmean(p[-MIN_READINGS:]):.2f} bar exceeds the "
                f"{w.pressure_max_bar:.2f} bar maximum: risk of bursting laterals or fittings.",
                {"pressure_bar": round(statistics.fmean(p[-MIN_READINGS:]), 2), "max_bar": w.pressure_max_bar},
            ))
    return findings


def check_consumption(volume_today_l: float, daily_requirement_l: float) -> list[Finding]:
    if daily_requirement_l <= 0 or volume_today_l <= EXCESS_CONSUMPTION_RATIO * daily_requirement_l:
        return []
    return [Finding(
        "excess_consumption", "warning",
        f"{volume_today_l:.0f} L applied today, {volume_today_l / daily_requirement_l:.0%} of the "
        f"estimated crop requirement ({daily_requirement_l:.0f} L).",
        {"volume_l": round(volume_today_l, 1), "requirement_l": round(daily_requirement_l, 1),
         "ratio_pct": round(100 * volume_today_l / daily_requirement_l, 1)},
    )]


def check_irrigation_response(
    volume_l: float, moisture_before: float | None, moisture_after: float | None, expected_rise: float
) -> list[Finding]:
    """After a completed irrigation, soil moisture should rise by a fair share of what the volume implies.

    ``expected_rise`` (% points) comes from the water balance; irrigations too small to move the
    sensors by at least one point are not judged.
    """
    if volume_l <= 0 or moisture_before is None or moisture_after is None or expected_rise < 1.0:
        return []
    rise = moisture_after - moisture_before
    if rise >= 0.3 * expected_rise:
        return []
    return [Finding(
        "no_moisture_response", "warning",
        f"{volume_l:.0f} L were applied but root-zone moisture changed by only {rise:+.1f} points "
        f"(about {expected_rise:.1f} expected): "
        "water may not be reaching the roots (blocked emitters, displaced drippers or sensor problem).",
        {"volume_l": round(volume_l, 1), "rise_pct": round(rise, 2), "expected_rise_pct": round(expected_rise, 2)},
    )]


def check_sensor_flatline(sensor_label: str, values: list[float], min_points: int = 12) -> list[Finding]:
    """A sensor that reports the exact same value for hours is usually stuck."""
    if len(values) < min_points or max(values) - min(values) > 1e-9:
        return []
    return [Finding(
        "sensor_stuck", "info",
        f"Sensor {sensor_label} has reported the same value ({values[-1]}) for its last {len(values)} readings.",
        {"value": values[-1], "points": len(values), "sensor": sensor_label},
    )]
