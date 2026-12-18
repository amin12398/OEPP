"""Farm → Greenhouse → Zone → Plant management and crop profiles."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..i18n import translate
from ..models import CropProfile, Farm, FarmMember, Greenhouse, Plant, Zone
from ..services import audit, billing
from .deps import (
    AdminAuth, Principal, SessionDep, UserAuth, client_ip, ensure_role, greenhouse_ids_for, readable, writable,
)

router = APIRouter(prefix="/api")


# ---- farms -----------------------------------------------------------------

@router.get("/farms", response_model=list[schemas.FarmOut])
def list_farms(p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Farm).order_by(Farm.id)
    farms = p.farm_ids()
    if farms is not None:
        q = q.where(Farm.id.in_(farms))
    return session.scalars(q).all()


@router.post("/farms", response_model=schemas.FarmOut, status_code=201)
def create_farm(body: schemas.FarmIn, p: Principal = AdminAuth, session: Session = SessionDep):
    """Farms are created by the platform team at onboarding; the creator becomes an owner."""
    farm = Farm(**body.model_dump())
    session.add(farm)
    session.flush()
    if p.user is not None:
        session.add(FarmMember(farm_id=farm.id, user_id=p.user.id, role="owner", created_at=utcnow()))
    session.commit()
    return farm


@router.get("/farms/{farm_id}", response_model=schemas.FarmOut)
def get_farm(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    return readable(session, p, Farm, farm_id)


@router.patch("/farms/{farm_id}", response_model=schemas.FarmOut)
def update_farm(farm_id: int, body: schemas.FarmUpdate, request: Request, p: Principal = UserAuth,
                session: Session = SessionDep):
    farm = writable(session, p, Farm, farm_id, role="owner")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(farm, k, v)
    audit.record(session, p, "farm.update", farm_id=farm.id, obj=farm, details=changes, ip=client_ip(request))
    session.commit()
    return farm


@router.delete("/farms/{farm_id}", status_code=204)
def delete_farm(farm_id: int, p: Principal = AdminAuth, session: Session = SessionDep):
    farm = readable(session, p, Farm, farm_id)
    session.delete(farm)
    session.commit()


# ---- greenhouses -----------------------------------------------------------

@router.get("/greenhouses", response_model=list[schemas.GreenhouseOut])
def list_greenhouses(farm_id: int | None = None, p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Greenhouse).order_by(Greenhouse.id)
    if farm_id is not None:
        q = q.where(Greenhouse.farm_id == farm_id)
    allowed = greenhouse_ids_for(session, p)
    if allowed is not None:
        q = q.where(Greenhouse.id.in_(allowed))
    return session.scalars(q).all()


@router.post("/greenhouses", response_model=schemas.GreenhouseOut, status_code=201)
def create_greenhouse(body: schemas.GreenhouseIn, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, body.farm_id)
    _check_band(body.air_temp_min_c, body.air_temp_max_c)
    gh = Greenhouse(**body.model_dump())
    session.add(gh)
    session.commit()
    return gh


def _check_band(t_min: float | None, t_max: float | None) -> None:
    if t_min is not None and t_max is not None and t_min >= t_max:
        raise HTTPException(422, "air_temp_min_c must be below air_temp_max_c")


@router.patch("/greenhouses/{gh_id}", response_model=schemas.GreenhouseOut)
def update_greenhouse(gh_id: int, body: schemas.GreenhouseUpdate, request: Request, p: Principal = UserAuth,
                      session: Session = SessionDep):
    gh = writable(session, p, Greenhouse, gh_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(gh, k, v)
    _check_band(gh.air_temp_min_c, gh.air_temp_max_c)
    audit.record(session, p, "greenhouse.update", farm_id=gh.farm_id, obj=gh, details=changes, ip=client_ip(request))
    session.commit()
    return gh


@router.delete("/greenhouses/{gh_id}", status_code=204)
def delete_greenhouse(gh_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    session.delete(writable(session, p, Greenhouse, gh_id, role="owner"))
    session.commit()


# ---- crop profiles (shared reference data) ---------------------------------

@router.get("/crop-profiles", response_model=list[schemas.CropProfileOut])
def list_crop_profiles(p: Principal = UserAuth, session: Session = SessionDep):
    return session.scalars(select(CropProfile).order_by(CropProfile.id)).all()


@router.post("/crop-profiles", response_model=schemas.CropProfileOut, status_code=201, dependencies=[AdminAuth])
def create_crop_profile(body: schemas.CropProfileIn, session: Session = SessionDep):
    if body.root_depth_max_m < body.root_depth_min_m:
        raise HTTPException(422, "root_depth_max_m must be ≥ root_depth_min_m")
    profile = CropProfile(**body.model_dump())
    session.add(profile)
    session.commit()
    return profile


# ---- zones -----------------------------------------------------------------

@router.get("/zones", response_model=list[schemas.ZoneOut])
def list_zones(greenhouse_id: int | None = None, p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Zone).order_by(Zone.id)
    if greenhouse_id is not None:
        q = q.where(Zone.greenhouse_id == greenhouse_id)
    allowed = greenhouse_ids_for(session, p)
    if allowed is not None:
        q = q.where(Zone.greenhouse_id.in_(allowed))
    return session.scalars(q).all()


@router.get("/zones/{zone_id}", response_model=schemas.ZoneOut)
def get_zone(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    return readable(session, p, Zone, zone_id)


@router.post("/zones", response_model=schemas.ZoneOut, status_code=201)
def create_zone(body: schemas.ZoneIn, request: Request, p: Principal = UserAuth, session: Session = SessionDep):
    gh = writable(session, p, Greenhouse, body.greenhouse_id)
    if body.crop_profile_id is not None and session.get(CropProfile, body.crop_profile_id) is None:
        raise HTTPException(404, f"CropProfile {body.crop_profile_id} not found")
    over = billing.zone_limit(session, gh.farm)
    if over is not None:
        plan, limit, used = over
        raise HTTPException(402, translate("plan_limit", {"plan": plan, "limit": limit, "used": used}, p.language))
    zone = Zone(**body.model_dump())
    session.add(zone)
    session.flush()
    audit.record(session, p, "zone.create", farm_id=gh.farm_id, obj=zone, details={"name": zone.name},
                 ip=client_ip(request))
    session.commit()
    return zone


@router.patch("/zones/{zone_id}", response_model=schemas.ZoneOut)
def update_zone(zone_id: int, body: schemas.ZoneUpdate, request: Request, p: Principal = UserAuth,
                session: Session = SessionDep):
    zone = writable(session, p, Zone, zone_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("crop_profile_id") is not None and session.get(CropProfile, changes["crop_profile_id"]) is None:
        raise HTTPException(404, f"CropProfile {changes['crop_profile_id']} not found")
    for k, v in changes.items():
        setattr(zone, k, v)
    if zone.wilting_point >= zone.field_capacity:
        session.rollback()
        raise HTTPException(422, "wilting_point must be below field_capacity")
    if zone.pressure_min_bar >= zone.pressure_max_bar:
        session.rollback()
        raise HTTPException(422, "pressure_min_bar must be below pressure_max_bar")
    audit.record(session, p, "zone.update", farm_id=zone.greenhouse.farm_id, obj=zone, details=changes,
                 ip=client_ip(request))
    session.commit()
    return zone


@router.delete("/zones/{zone_id}", status_code=204)
def delete_zone(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    session.delete(writable(session, p, Zone, zone_id, role="owner"))
    session.commit()


# ---- reference plants ------------------------------------------------------

@router.get("/zones/{zone_id}/plants", response_model=list[schemas.PlantOut])
def list_plants(zone_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    readable(session, p, Zone, zone_id)
    return session.scalars(select(Plant).where(Plant.zone_id == zone_id).order_by(Plant.id)).all()


@router.post("/zones/{zone_id}/plants", response_model=schemas.PlantOut, status_code=201)
def create_plant(zone_id: int, body: schemas.PlantIn, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Zone, zone_id)
    plant = Plant(zone_id=zone_id, **body.model_dump())
    session.add(plant)
    session.commit()
    return plant


@router.delete("/plants/{plant_id}", status_code=204)
def delete_plant(plant_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    plant = session.get(Plant, plant_id)
    if plant is None:
        raise HTTPException(404, f"Plant {plant_id} not found")
    ensure_role(session, p, session.get(Zone, plant.zone_id))
    session.delete(plant)
    session.commit()
