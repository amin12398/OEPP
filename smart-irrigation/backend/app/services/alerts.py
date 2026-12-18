from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import as_utc, utcnow
from ..intelligence.anomalies import Finding
from ..models import Alert
from . import notifications
from .notifications import SEVERITY_RANK


def raise_alert(
    session: Session,
    finding: Finding,
    *,
    greenhouse_id: int | None,
    zone_id: int | None = None,
    sensor_id: int | None = None,
) -> Alert:
    """Create an alert, or refresh the open alert of the same kind for the same target."""
    existing = session.scalars(
        select(Alert).where(
            Alert.kind == finding.kind,
            Alert.zone_id.is_(None) if zone_id is None else Alert.zone_id == zone_id,
            Alert.sensor_id.is_(None) if sensor_id is None else Alert.sensor_id == sensor_id,
            Alert.resolved_at.is_(None),
        )
    ).first()
    now = utcnow()
    if existing:
        escalated = SEVERITY_RANK.get(finding.severity, 0) > SEVERITY_RANK.get(existing.severity, 0)
        existing.last_seen_at = now
        existing.message = finding.message
        existing.details = finding.details
        existing.severity = finding.severity
        if escalated:
            notifications.notify_alert(session, existing)
        return existing
    alert = Alert(
        greenhouse_id=greenhouse_id,
        zone_id=zone_id,
        sensor_id=sensor_id,
        kind=finding.kind,
        severity=finding.severity,
        message=finding.message,
        details=finding.details,
        created_at=now,
        last_seen_at=now,
    )
    session.add(alert)
    session.flush()
    notifications.notify_alert(session, alert)
    return alert


def auto_resolve(session: Session, *, zone_id: int, kinds: set[str], still_active: set[str], quiet_minutes: int = 10) -> None:
    """Resolve open alerts of the given kinds that have not been seen for a while."""
    cutoff = utcnow() - timedelta(minutes=quiet_minutes)
    for alert in session.scalars(
        select(Alert).where(Alert.zone_id == zone_id, Alert.kind.in_(kinds), Alert.resolved_at.is_(None))
    ):
        if alert.kind not in still_active and as_utc(alert.last_seen_at) < cutoff:
            alert.resolved_at = utcnow()
            alert.details = {**(alert.details or {}), "auto_resolved": True}
