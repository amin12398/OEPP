"""Authentication and farm-level access control shared by all routers.

Three kinds of callers send ``Authorization: Bearer <token>``:

* users, with a session token from ``POST /api/auth/login``; their access is
  given per farm by a role (owner > manager > viewer), platform admins see all;
* field controllers and gateways, with a device key (``dk_…``) bound to one
  farm; they may only ingest readings, report valve states and poll commands;
* integrations, with the service token ``API_TOKEN`` (full access).

Objects the caller cannot read answer 404, so their existence is not revealed.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import as_utc, get_session, utcnow
from ..i18n import pick_language
from ..models import (
    Actuator, Alert, CropCycle, Device, DeviceKey, Farm, FarmMember, Greenhouse, IrrigationEvent, Recommendation,
    Schedule, Sensor, User, Zone,
)
from ..security import DEVICE_KEY_PREFIX, device_key_hash, read_token

ROLE_RANK = {"viewer": 1, "manager": 2, "owner": 3}


@dataclass
class Principal:
    kind: str  # user | device | service
    user: User | None = None
    device_farm_id: int | None = None
    roles: dict[int, str] = field(default_factory=dict)  # farm id → role
    language: str = "fr"

    @property
    def is_admin(self) -> bool:
        return self.kind == "service" or (self.user is not None and self.user.is_admin)

    @property
    def name(self) -> str:
        if self.user is not None:
            return self.user.email
        return "device" if self.kind == "device" else "service"

    def farm_ids(self) -> set[int] | None:
        """Farms this caller can read; None means every farm."""
        if self.is_admin:
            return None
        if self.kind == "device":
            return {self.device_farm_id} if self.device_farm_id is not None else set()
        return set(self.roles)

    def has_role(self, farm_id: int | None, role: str) -> bool:
        if self.is_admin:
            return True
        if self.kind != "user" or farm_id is None:
            return False
        return ROLE_RANK.get(self.roles.get(farm_id, ""), 0) >= ROLE_RANK[role]

    def can_read(self, farm_id: int | None) -> bool:
        if self.is_admin:
            return True
        if self.kind == "device":
            return farm_id is not None and farm_id == self.device_farm_id
        return self.has_role(farm_id, "viewer")


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def current_principal(
    request: Request,
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> Principal:
    token = _bearer(authorization)
    if token is None:
        raise _unauthorized()
    lang_header = request.headers.get("accept-language")

    if settings.api_token and hmac.compare_digest(token, settings.api_token):
        return Principal("service", language=pick_language(lang_header, "fr"))

    if token.startswith(DEVICE_KEY_PREFIX):
        key = session.scalars(select(DeviceKey).where(DeviceKey.key_hash == device_key_hash(token))).first()
        if key is None or key.revoked_at is not None:
            raise _unauthorized("Invalid or revoked device key")
        now = utcnow()
        # Write the usage time at most once a minute: devices call several times per minute.
        if key.last_used_at is None or (now - as_utc(key.last_used_at)).total_seconds() > 60:
            key.last_used_at = now
            session.commit()
        return Principal("device", device_farm_id=key.farm_id, language=pick_language(lang_header, "fr"))

    data = read_token(token)
    if data is None:
        raise _unauthorized("Invalid or expired session, please log in again")
    user = session.get(User, data.get("uid"))
    if user is None or not user.active or user.token_version != data.get("tv"):
        raise _unauthorized("Invalid or expired session, please log in again")
    roles = {m.farm_id: m.role for m in session.scalars(select(FarmMember).where(FarmMember.user_id == user.id))}
    return Principal("user", user=user, roles=roles, language=pick_language(lang_header, user.language))


def require_user(p: Principal = Depends(current_principal)) -> Principal:
    """People and integrations; device keys are refused."""
    if p.kind == "device":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device keys cannot use this endpoint")
    return p


def require_admin(p: Principal = Depends(require_user)) -> Principal:
    if not p.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrators only")
    return p


# ---- objects → farm --------------------------------------------------------

def farm_id_of(session: Session, obj) -> int | None:
    if isinstance(obj, Farm):
        return obj.id
    if isinstance(obj, (Greenhouse, Device)):
        return obj.farm_id
    if isinstance(obj, Zone):
        return obj.greenhouse.farm_id
    if isinstance(obj, Sensor):
        gh = session.get(Greenhouse, obj.greenhouse_id)
        return gh.farm_id if gh else None
    if isinstance(obj, (Actuator, Recommendation, IrrigationEvent, Schedule, CropCycle)):
        zone = session.get(Zone, obj.zone_id) if obj.zone_id is not None else None
        return zone.greenhouse.farm_id if zone else None
    if isinstance(obj, Alert):
        if obj.greenhouse_id is not None:
            gh = session.get(Greenhouse, obj.greenhouse_id)
            return gh.farm_id if gh else None
        zone = session.get(Zone, obj.zone_id) if obj.zone_id is not None else None
        return zone.greenhouse.farm_id if zone else None
    raise TypeError(f"no farm for {type(obj).__name__}")


def get_or_404(session: Session, model, obj_id: int):
    obj = session.get(model, obj_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} {obj_id} not found")
    return obj


def readable(session: Session, p: Principal, model, obj_id: int):
    """The object if the caller may see it, else 404."""
    obj = get_or_404(session, model, obj_id)
    if not p.can_read(farm_id_of(session, obj)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} {obj_id} not found")
    return obj


def ensure_role(session: Session, p: Principal, obj, role: str = "manager") -> None:
    farm_id = farm_id_of(session, obj)
    if not p.can_read(farm_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{type(obj).__name__} not found")
    if not p.has_role(farm_id, role):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This action needs the '{role}' role on the farm")


def writable(session: Session, p: Principal, model, obj_id: int, role: str = "manager"):
    """The object if the caller holds `role` (or higher) on its farm; 404 if unseen, 403 if read-only."""
    obj = get_or_404(session, model, obj_id)
    ensure_role(session, p, obj, role)
    return obj


def zone_ids_for(session: Session, p: Principal) -> set[int] | None:
    farms = p.farm_ids()
    if farms is None:
        return None
    if not farms:
        return set()
    return set(session.scalars(
        select(Zone.id).join(Greenhouse, Zone.greenhouse_id == Greenhouse.id).where(Greenhouse.farm_id.in_(farms))
    ))


def greenhouse_ids_for(session: Session, p: Principal) -> set[int] | None:
    farms = p.farm_ids()
    if farms is None:
        return None
    if not farms:
        return set()
    return set(session.scalars(select(Greenhouse.id).where(Greenhouse.farm_id.in_(farms))))


SessionDep = Depends(get_session)
Auth = Depends(current_principal)
UserAuth = Depends(require_user)
AdminAuth = Depends(require_admin)


def client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    return request.client.host if request.client else None
