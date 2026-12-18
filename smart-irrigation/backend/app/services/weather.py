"""Outside weather per farm: observed days and a short forecast.

The default provider is Open-Meteo (free, no key). It returns, per day, the
FAO-56 reference evapotranspiration computed from its weather model, air
temperatures, solar radiation and rain. These are *model values for the
farm's coordinates*, not measurements in the greenhouse: the platform uses
them only as an estimate, when the greenhouse has no air-temperature sensor,
and to look a few days ahead. Indoor ET0 = outside ET0 × greenhouse et_factor.

Set ``WEATHER_PROVIDER=none`` to switch it off (offline installs).
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import utcnow
from ..models import Farm, WeatherDay

log = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
DAILY_VARS = "et0_fao_evapotranspiration,temperature_2m_max,temperature_2m_min,shortwave_radiation_sum,precipitation_sum"
PAST_DAYS = 7
FORECAST_DAYS = 4  # today + 3 days

# A fetcher takes (latitude, longitude) and returns rows: {"day": date, "t_min_c", "t_max_c", "et0_mm",
# "radiation_mj_m2", "precipitation_mm"}. Tests and other providers plug in here.
Fetcher = Callable[[float, float], list[dict]]


def open_meteo(latitude: float, longitude: float, timeout: float = 15.0) -> list[dict]:
    query = urllib.parse.urlencode({
        "latitude": f"{latitude:.4f}",
        "longitude": f"{longitude:.4f}",
        "daily": DAILY_VARS,
        "past_days": PAST_DAYS,
        "forecast_days": FORECAST_DAYS,
        "timezone": "auto",
    })
    req = urllib.request.Request(f"{OPEN_METEO_URL}?{query}", headers={"User-Agent": "oepp-irrigation/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https URL)
        data = json.loads(resp.read().decode("utf-8"))
    return parse_open_meteo(data)


def parse_open_meteo(data: dict) -> list[dict]:
    daily = data.get("daily") or {}
    days = daily.get("time") or []

    def col(name: str) -> list:
        values = daily.get(name) or []
        return values + [None] * (len(days) - len(values))

    rows = []
    for d, et0, tmax, tmin, rad, rain in zip(
        days, col("et0_fao_evapotranspiration"), col("temperature_2m_max"), col("temperature_2m_min"),
        col("shortwave_radiation_sum"), col("precipitation_sum"),
    ):
        rows.append({
            "day": date.fromisoformat(d), "et0_mm": et0, "t_max_c": tmax, "t_min_c": tmin,
            "radiation_mj_m2": rad, "precipitation_mm": rain,
        })
    return rows


def provider() -> Fetcher | None:
    return open_meteo if settings.weather_provider == "open-meteo" else None


def store(session: Session, farm_id: int, rows: list[dict], today: date, source: str) -> int:
    now = utcnow()
    n = 0
    for r in rows:
        day = r["day"]
        wd = session.get(WeatherDay, (farm_id, day))
        if wd is None:
            wd = WeatherDay(farm_id=farm_id, day=day)
            session.add(wd)
        for k in ("t_min_c", "t_max_c", "et0_mm", "radiation_mj_m2", "precipitation_mm"):
            setattr(wd, k, r.get(k))
        wd.is_forecast = day > today
        wd.source = source
        wd.fetched_at = now
        n += 1
    session.flush()
    return n


def refresh_farm(session: Session, farm: Farm, fetcher: Fetcher | None = None, today: date | None = None) -> int:
    fetcher = fetcher or provider()
    if fetcher is None:
        return 0
    rows = fetcher(farm.latitude, farm.longitude)
    return store(session, farm.id, rows, today or utcnow().date(), settings.weather_provider)


def refresh_all(session: Session, fetcher: Fetcher | None = None) -> dict:
    stats = {"farms": 0, "days": 0, "errors": 0}
    fetcher = fetcher or provider()
    if fetcher is None:
        return stats
    for farm in session.scalars(select(Farm).order_by(Farm.id)):
        try:
            stats["days"] += refresh_farm(session, farm, fetcher)
            stats["farms"] += 1
        except Exception as exc:  # network errors must not stop the worker
            stats["errors"] += 1
            log.warning("weather for farm %s failed: %s", farm.id, exc)
    return stats


def days(session: Session, farm_id: int, start: date, end: date) -> list[WeatherDay]:
    return list(session.scalars(
        select(WeatherDay).where(WeatherDay.farm_id == farm_id, WeatherDay.day >= start, WeatherDay.day <= end)
        .order_by(WeatherDay.day)
    ))


def outdoor_et0(session: Session, farm_id: int, day: date) -> float | None:
    """Outside reference ET for a day; falls back to the day before (a late refresh)."""
    for d in (day, day - timedelta(days=1)):
        wd = session.get(WeatherDay, (farm_id, d))
        if wd is not None and wd.et0_mm is not None:
            return wd.et0_mm
    return None


def serialize(wd: WeatherDay) -> dict:
    return {
        "day": wd.day.isoformat(),
        "t_min_c": wd.t_min_c,
        "t_max_c": wd.t_max_c,
        "et0_mm": wd.et0_mm,
        "radiation_mj_m2": wd.radiation_mj_m2,
        "precipitation_mm": wd.precipitation_mm,
        "is_forecast": wd.is_forecast,
        "source": wd.source,
        "fetched_at": wd.fetched_at.isoformat() if isinstance(wd.fetched_at, datetime) else None,
        "kind": "forecast" if wd.is_forecast else "estimated",
    }
