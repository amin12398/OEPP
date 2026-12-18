"""Login, profile, farm teams, device keys and user administration."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import schemas
from ..db import utcnow
from ..models import DeviceKey, Farm, FarmMember, Notification, User
from ..security import (
    device_key_hash, hash_password, issue_token, login_throttle, new_device_key, verify_password,
)
from ..services import notifications
from .deps import AdminAuth, Principal, SessionDep, UserAuth, get_or_404, writable

router = APIRouter(prefix="/api")

# Answering a failed login takes as long for an unknown email as for a wrong password.
_DUMMY_HASH = hash_password("timing-equaliser")


def me_out(session: Session, user: User) -> schemas.MeOut:
    if user.is_admin:
        farms = [schemas.FarmAccess(id=f.id, name=f.name, role="owner")
                 for f in session.scalars(select(Farm).order_by(Farm.id))]
    else:
        farms = [
            schemas.FarmAccess(id=m.farm.id, name=m.farm.name, role=m.role)
            for m in sorted(user.memberships, key=lambda m: m.farm_id)
        ]
    return schemas.MeOut(**schemas.UserOut.model_validate(user).model_dump(), farms=farms)


def _user(p: Principal) -> User:
    if p.user is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a signed-in person can do this")
    return p.user


# ---- session ---------------------------------------------------------------

@router.post("/auth/login", response_model=schemas.LoginOut)
def login(body: schemas.LoginIn, request: Request, session: Session = SessionDep):
    email = body.email.strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    if login_throttle.blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts, try again in 15 minutes")
    user = session.scalars(select(User).where(User.email == email)).first()
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not ok or not user.active:
        login_throttle.fail(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password")
    login_throttle.reset(key)
    user.last_login_at = utcnow()
    session.commit()
    return schemas.LoginOut(token=issue_token(user.id, user.token_version), user=me_out(session, user))


@router.get("/auth/me", response_model=schemas.MeOut)
def get_me(p: Principal = UserAuth, session: Session = SessionDep):
    return me_out(session, _user(p))


@router.patch("/auth/me", response_model=schemas.MeOut)
def update_me(body: schemas.ProfileUpdate, p: Principal = UserAuth, session: Session = SessionDep):
    user = _user(p)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(user, k, v)
    if user.notify_channels and not user.phone:
        raise HTTPException(422, "Add a phone number to receive SMS or WhatsApp alerts")
    session.commit()
    return me_out(session, user)


@router.post("/auth/password", response_model=schemas.LoginOut)
def change_password(body: schemas.PasswordChange, p: Principal = UserAuth, session: Session = SessionDep):
    user = _user(p)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is wrong")
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # other sessions are signed out
    session.commit()
    return schemas.LoginOut(token=issue_token(user.id, user.token_version), user=me_out(session, user))


@router.post("/auth/logout-all", status_code=204)
def logout_everywhere(p: Principal = UserAuth, session: Session = SessionDep):
    _user(p).token_version += 1
    session.commit()


@router.post("/auth/test-notification", response_model=list[schemas.NotificationOut])
def test_notification(p: Principal = UserAuth, session: Session = SessionDep):
    user = _user(p)
    if not user.phone or not user.notify_channels:
        raise HTTPException(422, "Set a phone number and at least one channel first")
    queued = notifications.notify_test(session, user)
    session.commit()
    return queued


@router.get("/auth/notifications", response_model=list[schemas.NotificationOut])
def my_notifications(limit: int = 50, p: Principal = UserAuth, session: Session = SessionDep):
    user = _user(p)
    return session.scalars(
        select(Notification).where(Notification.user_id == user.id)
        .order_by(Notification.id.desc()).limit(min(limit, 200))
    ).all()


# ---- farm team -------------------------------------------------------------

def _member_out(m: FarmMember) -> schemas.MemberOut:
    return schemas.MemberOut(user_id=m.user_id, email=m.user.email, name=m.user.name, role=m.role,
                             phone=m.user.phone, active=m.user.active)


def _owner_count(session: Session, farm_id: int) -> int:
    return session.scalar(select(func.count()).select_from(FarmMember).where(
        FarmMember.farm_id == farm_id, FarmMember.role == "owner")) or 0


@router.get("/farms/{farm_id}/members", response_model=list[schemas.MemberOut])
def list_members(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, farm_id, role="viewer")
    members = session.scalars(select(FarmMember).where(FarmMember.farm_id == farm_id)).all()
    return [_member_out(m) for m in sorted(members, key=lambda m: (m.role != "owner", m.user.name))]


@router.post("/farms/{farm_id}/members", response_model=schemas.MemberOut, status_code=201)
def add_member(farm_id: int, body: schemas.MemberIn, p: Principal = UserAuth, session: Session = SessionDep):
    """Give a person access to the farm; creates their account when the email is new."""
    writable(session, p, Farm, farm_id, role="owner")
    email = body.email.strip().lower()
    user = session.scalars(select(User).where(User.email == email)).first()
    if user is None:
        if not body.password or not body.name:
            raise HTTPException(422, "New person: give a name and a first password (10 characters or more)")
        user = User(email=email, name=body.name, password_hash=hash_password(body.password),
                    phone=body.phone, language=body.language, notify_channels=[], created_at=utcnow())
        session.add(user)
        session.flush()
    elif session.get(FarmMember, (farm_id, user.id)) is not None:
        raise HTTPException(409, "This person is already a member of the farm")
    member = FarmMember(farm_id=farm_id, user_id=user.id, role=body.role, created_at=utcnow())
    session.add(member)
    session.commit()
    session.refresh(member)
    return _member_out(member)


@router.patch("/farms/{farm_id}/members/{user_id}", response_model=schemas.MemberOut)
def change_role(farm_id: int, user_id: int, body: schemas.MemberUpdate, p: Principal = UserAuth,
                session: Session = SessionDep):
    writable(session, p, Farm, farm_id, role="owner")
    member = session.get(FarmMember, (farm_id, user_id))
    if member is None:
        raise HTTPException(404, "Member not found")
    if member.role == "owner" and body.role != "owner" and _owner_count(session, farm_id) <= 1:
        raise HTTPException(409, "A farm needs at least one owner")
    member.role = body.role
    session.commit()
    return _member_out(member)


@router.delete("/farms/{farm_id}/members/{user_id}", status_code=204)
def remove_member(farm_id: int, user_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, farm_id, role="owner")
    member = session.get(FarmMember, (farm_id, user_id))
    if member is None:
        raise HTTPException(404, "Member not found")
    if member.role == "owner" and _owner_count(session, farm_id) <= 1:
        raise HTTPException(409, "A farm needs at least one owner")
    session.delete(member)
    session.commit()


# ---- device keys -----------------------------------------------------------

@router.get("/farms/{farm_id}/device-keys", response_model=list[schemas.DeviceKeyOut])
def list_device_keys(farm_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, farm_id, role="manager")
    return session.scalars(select(DeviceKey).where(DeviceKey.farm_id == farm_id).order_by(DeviceKey.id)).all()


@router.post("/farms/{farm_id}/device-keys", response_model=schemas.DeviceKeyCreated, status_code=201)
def create_device_key(farm_id: int, body: schemas.DeviceKeyIn, p: Principal = UserAuth,
                      session: Session = SessionDep):
    """New key for the farm's controllers. The key is returned only in this answer."""
    writable(session, p, Farm, farm_id, role="manager")
    key = new_device_key()
    dk = DeviceKey(farm_id=farm_id, name=body.name, key_hash=device_key_hash(key), prefix=key[:10],
                   created_at=utcnow())
    session.add(dk)
    session.commit()
    return schemas.DeviceKeyCreated(**schemas.DeviceKeyOut.model_validate(dk).model_dump(), key=key)


@router.delete("/farms/{farm_id}/device-keys/{key_id}", response_model=schemas.DeviceKeyOut)
def revoke_device_key(farm_id: int, key_id: int, p: Principal = UserAuth, session: Session = SessionDep):
    writable(session, p, Farm, farm_id, role="manager")
    dk = session.get(DeviceKey, key_id)
    if dk is None or dk.farm_id != farm_id:
        raise HTTPException(404, "Device key not found")
    dk.revoked_at = dk.revoked_at or utcnow()
    session.commit()
    return dk


# ---- platform administration -------------------------------------------------

@router.get("/users", response_model=list[schemas.UserOut], dependencies=[AdminAuth])
def list_users(session: Session = SessionDep):
    return session.scalars(select(User).order_by(User.id)).all()


@router.post("/users", response_model=schemas.UserOut, status_code=201, dependencies=[AdminAuth])
def create_user(body: schemas.UserCreate, session: Session = SessionDep):
    user = User(
        email=body.email.strip().lower(), name=body.name, password_hash=hash_password(body.password),
        is_admin=body.is_admin, language=body.language, phone=body.phone, notify_channels=[], created_at=utcnow(),
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "A user with this email already exists") from None
    return user


@router.patch("/users/{user_id}", response_model=schemas.UserOut)
def update_user(user_id: int, body: schemas.UserAdminUpdate, p: Principal = AdminAuth,
                session: Session = SessionDep):
    user = get_or_404(session, User, user_id)
    changes = body.model_dump(exclude_unset=True)
    if p.user is not None and p.user.id == user.id and (changes.get("is_admin") is False or changes.get("active") is False):
        raise HTTPException(409, "You cannot remove your own administrator access")
    if "password" in changes:
        user.password_hash = hash_password(changes.pop("password"))
        user.token_version += 1
    if changes.get("active") is False:
        user.token_version += 1
    for k, v in changes.items():
        setattr(user, k, v)
    session.commit()
    return user
