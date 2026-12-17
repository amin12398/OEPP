"""Create crop profiles and a demo tomato farm in the Souss-Massa region.

Usage: ``python -m app.seed`` (idempotent: does nothing if a farm already exists).
The sensor and valve keys match those used by ``simulator/simulate.py``.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SessionLocal, init_db
from .intelligence.crop import DEFAULT_CROPS
from .intelligence.validation import unit_for
from .models import Actuator, CropProfile, Farm, Greenhouse, Plant, Schedule, Sensor, Zone

DEMO_ZONES = [
    # name, planting date, automation mode
    ("Zone 1 – Nord", date(2026, 9, 15), "approval"),
    ("Zone 2 – Centre", date(2026, 10, 20), "approval"),
    ("Zone 3 – Sud", date(2026, 11, 20), "manual"),
]


def seed_crop_profiles(session: Session) -> dict[str, CropProfile]:
    profiles = {p.crop: p for p in session.scalars(select(CropProfile))}
    for name, c in DEFAULT_CROPS.items():
        if name in profiles:
            continue
        p = CropProfile(
            crop=name, variety="generic",
            kc_ini=c.kc_ini, kc_mid=c.kc_mid, kc_end=c.kc_end,
            stage_ini_days=c.stage_ini_days, stage_dev_days=c.stage_dev_days,
            stage_mid_days=c.stage_mid_days, stage_late_days=c.stage_late_days,
            root_depth_min_m=c.root_depth_min_m, root_depth_max_m=c.root_depth_max_m,
            depletion_fraction=c.depletion_fraction,
            ec_threshold_ds_m=c.ec_threshold_ds_m, ec_slope_pct_per_ds_m=c.ec_slope_pct_per_ds_m,
            notes="FAO-56 / FAO-29 defaults for greenhouse production; calibrate per variety.",
        )
        session.add(p)
        profiles[name] = p
    session.flush()
    return profiles


def seed_demo(session: Session) -> Farm | None:
    profiles = seed_crop_profiles(session)
    if session.scalars(select(Farm)).first():
        return None
    farm = Farm(name="Domaine Chtouka (démo)", region="Souss-Massa", latitude=30.07, longitude=-9.58)
    session.add(farm)
    session.flush()
    gh = Greenhouse(
        farm_id=farm.id, name="Serre A", area_m2=3000, cover_type="polyethylene (canary type)",
        et_factor=0.7, water_ec_ds_m=1.2,
    )
    session.add(gh)
    session.flush()
    session.add_all([
        Sensor(key="gh1-air-t", device_id="esp32-gh1-climate", greenhouse_id=gh.id,
               metric="air_temperature", unit=unit_for("air_temperature")),
        Sensor(key="gh1-air-rh", device_id="esp32-gh1-climate", greenhouse_id=gh.id,
               metric="air_humidity", unit=unit_for("air_humidity")),
    ])
    for i, (name, planted, mode) in enumerate(DEMO_ZONES, start=1):
        plants = 2200  # ~2.2 plants/m² on 1000 m²
        zone = Zone(
            greenhouse_id=gh.id, name=name, crop_profile_id=profiles["tomato"].id, planting_date=planted,
            area_m2=1000, plant_count=plants, soil_type="sandy loam",
            field_capacity=0.30, wilting_point=0.13, wetted_fraction=0.6,
            emitter_count=plants, emitter_flow_lph=2.0, application_efficiency=0.9,
            pressure_min_bar=0.8, pressure_max_bar=2.5, automation_mode=mode, max_daily_volume_l=20000,
        )
        session.add(zone)
        session.flush()
        dev = f"esp32-gh1-z{i}"
        for key, metric, depth in [
            (f"gh1-z{i}-moist-a", "soil_moisture", 15),
            (f"gh1-z{i}-moist-b", "soil_moisture", 30),
            (f"gh1-z{i}-soil-t", "soil_temperature", 15),
            (f"gh1-z{i}-ec", "ec", 15),
            (f"gh1-z{i}-flow", "water_flow", None),
            (f"gh1-z{i}-pres", "water_pressure", None),
        ]:
            session.add(Sensor(key=key, device_id=dev, greenhouse_id=gh.id, zone_id=zone.id,
                               metric=metric, unit=unit_for(metric), depth_cm=depth))
        session.add(Actuator(key=f"gh1-z{i}-valve", device_id=dev, zone_id=zone.id, kind="valve"))
        for row in (1, 5, 9):
            session.add(Plant(zone_id=zone.id, label=f"Z{i}-R{row}-P20", row=row, position=20,
                              notes="Reference plant for visual checks"))
        if mode == "manual":
            session.add(Schedule(zone_id=zone.id, start_time="09:00", duration_min=20))
    session.flush()
    return farm


def main() -> None:
    init_db()
    with SessionLocal() as session:
        farm = seed_demo(session)
        session.commit()
    print("Demo farm created." if farm else "Database already has a farm: crop profiles checked, nothing else changed.")


if __name__ == "__main__":
    main()
