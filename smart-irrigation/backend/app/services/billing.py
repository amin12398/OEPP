"""Plans and subscriptions: which limits apply to a farm."""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Farm, Greenhouse, Organization, Subscription, Zone


def active_subscription(session: Session, organization_id: int, today: date | None = None) -> Subscription | None:
    today = today or utcnow().date()
    return session.scalars(
        select(Subscription).where(
            Subscription.organization_id == organization_id,
            Subscription.status.in_(("trial", "active", "past_due")),
            Subscription.starts_on <= today,
            or_(Subscription.ends_on.is_(None), Subscription.ends_on >= today),
        ).order_by(Subscription.starts_on.desc())
    ).first()


def zones_used(session: Session, organization_id: int) -> int:
    return session.scalar(
        select(func.count(Zone.id)).join(Greenhouse, Zone.greenhouse_id == Greenhouse.id)
        .join(Farm, Greenhouse.farm_id == Farm.id).where(Farm.organization_id == organization_id)
    ) or 0


def zone_limit(session: Session, farm: Farm) -> tuple[str, int, int] | None:
    """(plan name, limit, zones in use) when adding a zone would exceed the plan; None when allowed.

    Farms without an organization or a subscription are not limited (pilots, self-hosted installs)."""
    if farm.organization_id is None:
        return None
    sub = active_subscription(session, farm.organization_id)
    if sub is None or sub.plan.max_zones is None:
        return None
    used = zones_used(session, farm.organization_id)
    if used + 1 > sub.plan.max_zones:
        return sub.plan.name, sub.plan.max_zones, used
    return None


def usage(session: Session, org: Organization) -> dict:
    sub = active_subscription(session, org.id)
    return {
        "organization_id": org.id,
        "farms": len(org.farms),
        "zones": zones_used(session, org.id),
        "plan": sub.plan.name if sub else None,
        "max_zones": sub.plan.max_zones if sub else None,
        "subscription_status": sub.status if sub else None,
        "ends_on": sub.ends_on.isoformat() if sub and sub.ends_on else None,
    }
