"""Create crop profiles and a demo tomato farm in the Souss-Massa region.

Usage: ``python -m app.seed`` (idempotent: does nothing if a farm already exists).
The sensor and valve keys match those used by ``simulator/simulate.py``.

Accounts created with the demo farm (values from the environment, or
generated and printed once):

* ``ADMIN_EMAIL`` / ``ADMIN_PASSWORD``: platform administrator, owner of the farm;
* ``DEMO_DEVICE_KEY``: device key used by the simulator (``dk_…``).
"""

from __future__ import annotations

import os
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SessionLocal, init_db
from .intelligence.crop import DEFAULT_CROPS
from .intelligence.validation import unit_for
from .db import utcnow
from .models import (
    Actuator, CropCycle, CropProfile, Device, DeviceKey, Farm, FarmMember, Greenhouse, Organization, Plan, Plant,
    Schedule, Sensor, Subscription, User, Zone,
)
from .security import DEVICE_KEY_PREFIX, device_key_hash, hash_password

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


def seed_accounts(session: Session, farm: Farm) -> dict[str, str]:
    """Administrator (owner of the demo farm) and the simulator's device key. Returns generated secrets."""
    generated: dict[str, str] = {}
    email = os.getenv("ADMIN_EMAIL", "admin@oepp.local").strip().lower()
    admin = session.scalars(select(User).where(User.email == email)).first()
    if admin is None:
        password = os.getenv("ADMIN_PASSWORD") or secrets.token_urlsafe(12)
        if not os.getenv("ADMIN_PASSWORD"):
            generated["ADMIN_PASSWORD"] = password
        admin = User(email=email, name="Administrateur", password_hash=hash_password(password), is_admin=True,
                     language="fr", notify_channels=[], created_at=utcnow())
        session.add(admin)
        session.flush()
    session.add(FarmMember(farm_id=farm.id, user_id=admin.id, role="owner", created_at=utcnow()))
    key = os.getenv("DEMO_DEVICE_KEY") or DEVICE_KEY_PREFIX + secrets.token_urlsafe(24)
    if not os.getenv("DEMO_DEVICE_KEY"):
        generated["DEMO_DEVICE_KEY"] = key
    if not key.startswith(DEVICE_KEY_PREFIX):
        raise SystemExit(f"DEMO_DEVICE_KEY must start with '{DEVICE_KEY_PREFIX}'")
    if session.scalars(select(DeviceKey).where(DeviceKey.key_hash == device_key_hash(key))).first() is None:
        session.add(DeviceKey(farm_id=farm.id, name="Simulator / demo controllers", key_hash=device_key_hash(key),
                              prefix=key[:10], created_at=utcnow()))
    session.flush()
    return generated


def seed_plans(session: Session) -> Plan:
    """A pilot plan, so subscriptions can be recorded; prices and limits are set by the platform team."""
    plan = session.scalars(select(Plan).where(Plan.code == "pilot")).first()
    if plan is None:
        plan = Plan(code="pilot", name="Pilote", max_zones=10, max_farms=1, price_mad_per_zone_season=None,
                    features=["monitoring", "recommendations", "alerts", "sms"], active=True)
        session.add(plan)
        session.flush()
    return plan


def seed_demo(session: Session) -> Farm | None:
    profiles = seed_crop_profiles(session)
    plan = seed_plans(session)
    if session.scalars(select(Farm)).first():
        return None
    org = Organization(name="Client démo", status="active", created_at=utcnow())
    session.add(org)
    session.flush()
    session.add(Subscription(organization_id=org.id, plan_id=plan.id, starts_on=date(2026, 9, 1),
                             ends_on=date(2027, 6, 30), zones_billed=3, status="trial",
                             notes="Demo subscription", created_at=utcnow()))
    farm = Farm(name="Domaine Chtouka (démo)", region="Souss-Massa", latitude=30.07, longitude=-9.58,
                organization_id=org.id, water_source="well")
    session.add(farm)
    session.flush()
    # The air-temperature band is an EXAMPLE for the demo: set the real one with the farm's agronomist.
    gh = Greenhouse(
        farm_id=farm.id, name="Serre A", area_m2=3000, cover_type="polyethylene (canary type)",
        et_factor=0.7, water_ec_ds_m=1.2, air_temp_min_c=10.0, air_temp_max_c=35.0,
    )
    session.add(gh)
    session.flush()
    session.add_all([
        Sensor(key="gh1-air-t", device_id="esp32-gh1-climate", greenhouse_id=gh.id,
               metric="air_temperature", unit=unit_for("air_temperature")),
        Sensor(key="gh1-air-rh", device_id="esp32-gh1-climate", greenhouse_id=gh.id,
               metric="air_humidity", unit=unit_for("air_humidity")),
    ])
    session.add(Device(device_id="esp32-gh1-climate", farm_id=farm.id, name="Climat serre A", kind="controller",
                       sample_period_s=15, created_at=utcnow()))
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
        session.add(CropCycle(zone_id=zone.id, crop_profile_id=profiles["tomato"].id, variety="demo",
                              planted_on=planted, plant_count=plants, created_at=utcnow()))
        dev = f"esp32-gh1-z{i}"
        session.add(Device(device_id=dev, farm_id=farm.id, name=f"Contrôleur {name}", kind="controller",
                           sample_period_s=15, created_at=utcnow()))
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
        generated = seed_accounts(session, farm) if farm else {}
        session.commit()
    if not farm:
        print("Database already has a farm: crop profiles checked, nothing else changed.")
        return
    print(f"Demo farm created. Administrator: {os.getenv('ADMIN_EMAIL', 'admin@oepp.local')}")
    for name, value in generated.items():
        # Printed once so the operator can log in / start the simulator; not stored in clear anywhere.
        print(f"  {name}={value}")


if __name__ == "__main__":
    main()
