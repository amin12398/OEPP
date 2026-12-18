"""SaaS administration: pricing plans, customer organizations and their subscriptions.

Platform admins manage everything here. Farm owners can read their own
organization, its subscription and its usage (zones billed vs configured).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..models import Farm, Organization, Plan, Subscription
from ..services import audit, billing
from .deps import AdminAuth, Principal, SessionDep, UserAuth, client_ip, get_or_404

router = APIRouter(prefix="/api")


def _owned_org_ids(session: Session, p: Principal) -> set[int] | None:
    if p.is_admin:
        return None
    owner_farms = [f for f, r in p.roles.items() if r == "owner"]
    if not owner_farms:
        return set()
    return {
        o for o in session.scalars(select(Farm.organization_id).where(Farm.id.in_(owner_farms))) if o is not None
    }


def _readable_org(session: Session, p: Principal, org_id: int) -> Organization:
    org = get_or_404(session, Organization, org_id)
    allowed = _owned_org_ids(session, p)
    if allowed is not None and org.id not in allowed:
        raise HTTPException(404, f"Organization {org_id} not found")
    return org


# ---- plans -----------------------------------------------------------------

@router.get("/plans", response_model=list[schemas.PlanOut])
def list_plans(p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Plan).order_by(Plan.id)
    if not p.is_admin:
        q = q.where(Plan.active.is_(True))
    return session.scalars(q).all()


@router.post("/plans", response_model=schemas.PlanOut, status_code=201)
def create_plan(body: schemas.PlanIn, request: Request, p: Principal = AdminAuth, session: Session = SessionDep):
    plan = Plan(**body.model_dump())
    session.add(plan)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Plan '{body.code}' already exists") from None
    audit.record(session, p, "plan.create", farm_id=None, obj=plan, details=body.model_dump(), ip=client_ip(request))
    session.commit()
    return plan


@router.put("/plans/{plan_id}", response_model=schemas.PlanOut)
def update_plan(plan_id: int, body: schemas.PlanIn, request: Request, p: Principal = AdminAuth,
                session: Session = SessionDep):
    plan = get_or_404(session, Plan, plan_id)
    for k, v in body.model_dump().items():
        setattr(plan, k, v)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, f"Plan '{body.code}' already exists") from None
    audit.record(session, p, "plan.update", farm_id=None, obj=plan, details=body.model_dump(), ip=client_ip(request))
    session.commit()
    return plan


# ---- organizations ---------------------------------------------------------

@router.get("/organizations", response_model=list[schemas.OrganizationOut])
def list_organizations(p: Principal = UserAuth, session: Session = SessionDep):
    q = select(Organization).order_by(Organization.id)
    allowed = _owned_org_ids(session, p)
    if allowed is not None:
        q = q.where(Organization.id.in_(allowed or {-1}))
    return session.scalars(q).all()


@router.post("/organizations", response_model=schemas.OrganizationOut, status_code=201)
def create_organization(body: schemas.OrganizationIn, request: Request, p: Principal = AdminAuth,
                        session: Session = SessionDep):
    org = Organization(created_at=utcnow(), **body.model_dump())
    session.add(org)
    session.flush()
    audit.record(session, p, "organization.create", farm_id=None, obj=org, details=body.model_dump(),
                 ip=client_ip(request))
    session.commit()
    return org


@router.patch("/organizations/{org_id}", response_model=schemas.OrganizationOut)
def update_organization(org_id: int, body: schemas.OrganizationUpdate, request: Request, p: Principal = AdminAuth,
                        session: Session = SessionDep):
    org = get_or_404(session, Organization, org_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(org, k, v)
    audit.record(session, p, "organization.update", farm_id=None, obj=org, details=changes, ip=client_ip(request))
    session.commit()
    return org


@router.get("/organizations/{org_id}/usage")
def organization_usage(org_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    org = _readable_org(session, p, org_id)
    out = billing.usage(session, org)
    out["farm_list"] = [{"id": f.id, "name": f.name} for f in org.farms]
    return out


@router.put("/organizations/{org_id}/farms/{farm_id}", status_code=204)
def attach_farm(org_id: int, farm_id: int, request: Request, p: Principal = AdminAuth, session: Session = SessionDep):
    org = get_or_404(session, Organization, org_id)
    farm = get_or_404(session, Farm, farm_id)
    farm.organization_id = org.id
    audit.record(session, p, "organization.attach_farm", farm_id=farm.id, obj=org, details={"farm_id": farm.id},
                 ip=client_ip(request))
    session.commit()


# ---- subscriptions ---------------------------------------------------------

@router.get("/organizations/{org_id}/subscriptions", response_model=list[schemas.SubscriptionOut])
def list_subscriptions(org_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    _readable_org(session, p, org_id)
    return session.scalars(
        select(Subscription).where(Subscription.organization_id == org_id).order_by(Subscription.starts_on.desc())
    ).all()


def _check_subscription(session: Session, body: schemas.SubscriptionIn) -> None:
    get_or_404(session, Plan, body.plan_id)
    if body.ends_on is not None and body.ends_on < body.starts_on:
        raise HTTPException(422, "ends_on must be on or after starts_on")


@router.post("/organizations/{org_id}/subscriptions", response_model=schemas.SubscriptionOut, status_code=201)
def create_subscription(org_id: int, body: schemas.SubscriptionIn, request: Request, p: Principal = AdminAuth,
                        session: Session = SessionDep):
    get_or_404(session, Organization, org_id)
    _check_subscription(session, body)
    sub = Subscription(organization_id=org_id, created_at=utcnow(), **body.model_dump())
    session.add(sub)
    session.flush()
    audit.record(session, p, "subscription.create", farm_id=None, obj=sub, details=body.model_dump(),
                 ip=client_ip(request))
    session.commit()
    session.refresh(sub)
    return sub


@router.put("/subscriptions/{sub_id}", response_model=schemas.SubscriptionOut)
def update_subscription(sub_id: int, body: schemas.SubscriptionIn, request: Request, p: Principal = AdminAuth,
                        session: Session = SessionDep):
    sub = get_or_404(session, Subscription, sub_id)
    _check_subscription(session, body)
    for k, v in body.model_dump().items():
        setattr(sub, k, v)
    audit.record(session, p, "subscription.update", farm_id=None, obj=sub, details=body.model_dump(),
                 ip=client_ip(request))
    session.commit()
    session.refresh(sub)
    return sub
