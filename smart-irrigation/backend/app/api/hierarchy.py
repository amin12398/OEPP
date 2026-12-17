"""Farm → Greenhouse → Zone → Plant management and crop profiles."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import schemas
from ..models import CropProfile, Farm, Greenhouse, Plant, Zone
from .deps import SessionDep, Writer, get_or_404

router = APIRouter(prefix="/api")


@router.get("/farms", response_model=list[schemas.FarmOut])
def list_farms(session: Session = SessionDep):
    return session.scalars(select(Farm).order_by(Farm.id)).all()


@router.post("/farms", response_model=schemas.FarmOut, status_code=201, dependencies=[Writer])
def create_farm(body: schemas.FarmIn, session: Session = SessionDep):
    farm = Farm(**body.model_dump())
    session.add(farm)
    session.commit()
    return farm


@router.get("/greenhouses", response_model=list[schemas.GreenhouseOut])
def list_greenhouses(farm_id: int | None = None, session: Session = SessionDep):
    q = select(Greenhouse).order_by(Greenhouse.id)
    if farm_id is not None:
        q = q.where(Greenhouse.farm_id == farm_id)
    return session.scalars(q).all()


@router.post("/greenhouses", response_model=schemas.GreenhouseOut, status_code=201, dependencies=[Writer])
def create_greenhouse(body: schemas.GreenhouseIn, session: Session = SessionDep):
    get_or_404(session, Farm, body.farm_id)
    gh = Greenhouse(**body.model_dump())
    session.add(gh)
    session.commit()
    return gh


@router.get("/crop-profiles", response_model=list[schemas.CropProfileOut])
def list_crop_profiles(session: Session = SessionDep):
    return session.scalars(select(CropProfile).order_by(CropProfile.id)).all()


@router.post("/crop-profiles", response_model=schemas.CropProfileOut, status_code=201, dependencies=[Writer])
def create_crop_profile(body: schemas.CropProfileIn, session: Session = SessionDep):
    if body.root_depth_max_m < body.root_depth_min_m:
        raise HTTPException(422, "root_depth_max_m must be ≥ root_depth_min_m")
    profile = CropProfile(**body.model_dump())
    session.add(profile)
    session.commit()
    return profile


@router.get("/zones", response_model=list[schemas.ZoneOut])
def list_zones(greenhouse_id: int | None = None, session: Session = SessionDep):
    q = select(Zone).order_by(Zone.id)
    if greenhouse_id is not None:
        q = q.where(Zone.greenhouse_id == greenhouse_id)
    return session.scalars(q).all()


@router.get("/zones/{zone_id}", response_model=schemas.ZoneOut)
def get_zone(zone_id: int, session: Session = SessionDep):
    return get_or_404(session, Zone, zone_id)


@router.post("/zones", response_model=schemas.ZoneOut, status_code=201, dependencies=[Writer])
def create_zone(body: schemas.ZoneIn, session: Session = SessionDep):
    get_or_404(session, Greenhouse, body.greenhouse_id)
    if body.crop_profile_id is not None:
        get_or_404(session, CropProfile, body.crop_profile_id)
    zone = Zone(**body.model_dump())
    session.add(zone)
    session.commit()
    return zone


@router.patch("/zones/{zone_id}", response_model=schemas.ZoneOut, dependencies=[Writer])
def update_zone(zone_id: int, body: schemas.ZoneUpdate, session: Session = SessionDep):
    zone = get_or_404(session, Zone, zone_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("crop_profile_id") is not None:
        get_or_404(session, CropProfile, changes["crop_profile_id"])
    for k, v in changes.items():
        setattr(zone, k, v)
    if zone.wilting_point >= zone.field_capacity:
        raise HTTPException(422, "wilting_point must be below field_capacity")
    if zone.pressure_min_bar >= zone.pressure_max_bar:
        raise HTTPException(422, "pressure_min_bar must be below pressure_max_bar")
    session.commit()
    return zone


@router.get("/zones/{zone_id}/plants", response_model=list[schemas.PlantOut])
def list_plants(zone_id: int, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    return session.scalars(select(Plant).where(Plant.zone_id == zone_id).order_by(Plant.id)).all()


@router.post("/zones/{zone_id}/plants", response_model=schemas.PlantOut, status_code=201, dependencies=[Writer])
def create_plant(zone_id: int, body: schemas.PlantIn, session: Session = SessionDep):
    get_or_404(session, Zone, zone_id)
    plant = Plant(zone_id=zone_id, **body.model_dump())
    session.add(plant)
    session.commit()
    return plant
