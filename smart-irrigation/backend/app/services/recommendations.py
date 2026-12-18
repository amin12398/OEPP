from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import utcnow
from ..intelligence.water_balance import recommend
from ..models import Recommendation, Zone
from . import zone_state


def compute(session: Session, zone: Zone) -> Recommendation:
    """Run the engine for a zone and store the result.

    Older pending recommendations for the zone are superseded: only the latest
    one can be approved, so a farmer never executes a stale dose.
    """
    result = recommend(zone_state.build_inputs(session, zone))
    session.execute(
        update(Recommendation)
        .where(Recommendation.zone_id == zone.id, Recommendation.status == "pending")
        .values(status="superseded")
    )
    rec = Recommendation(
        zone_id=zone.id,
        created_at=utcnow(),
        should_irrigate=result.should_irrigate,
        urgency=result.urgency,
        volume_l=result.volume_l,
        duration_min=result.duration_min,
        gross_mm=result.gross_mm,
        etc_mm=result.etc_mm,
        daily_requirement_l=result.daily_requirement_l,
        depletion_pct=result.depletion_pct,
        confidence=result.confidence,
        details=result.to_dict(),
        status="pending" if result.should_irrigate else "info",
    )
    session.add(rec)
    session.flush()
    return rec


def latest(session: Session, zone_id: int) -> Recommendation | None:
    return session.scalars(
        select(Recommendation).where(Recommendation.zone_id == zone_id).order_by(Recommendation.id.desc())
    ).first()
