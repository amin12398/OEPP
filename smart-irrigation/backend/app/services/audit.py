"""Audit trail: who changed which setting, approved which irrigation, sent which command."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import AuditLog


def _clean(value: Any) -> Any:
    """JSON-safe copy of details (dates and decimals become strings)."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items() if k not in ("password", "password_hash")}
    if isinstance(value, (list, tuple, set)):
        return [_clean(v) for v in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def record(
    session: Session,
    actor,
    action: str,
    *,
    farm_id: int | None,
    obj: Any = None,
    details: dict | None = None,
    ip: str | None = None,
) -> AuditLog:
    """`actor` is a Principal, or a plain string for the system ("system", "worker")."""
    if isinstance(actor, str):
        name, user_id = actor, None
    else:
        name = actor.name
        user_id = actor.user.id if getattr(actor, "user", None) is not None else None
    entry = AuditLog(
        at=utcnow(),
        farm_id=farm_id,
        user_id=user_id,
        actor=name,
        action=action,
        object_type=type(obj).__name__ if obj is not None else None,
        object_id=getattr(obj, "id", None) if obj is not None else None,
        details=_clean(details or {}),
        ip=ip,
    )
    session.add(entry)
    return entry
