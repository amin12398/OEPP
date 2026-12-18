"""Administration commands.

  python -m app.manage create-user EMAIL NAME [--admin] [--farm ID --role owner|manager|viewer]
  python -m app.manage set-password EMAIL
  python -m app.manage device-key FARM_ID NAME

Passwords are read from the terminal (or the PASSWORD environment variable), never from arguments.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlalchemy import select

from .db import SessionLocal, init_db, utcnow
from .models import DeviceKey, Farm, FarmMember, User
from .security import device_key_hash, hash_password, new_device_key


def _password() -> str:
    pw = os.getenv("PASSWORD") or getpass.getpass("Password (10+ characters): ")
    if len(pw) < 10:
        sys.exit("Password too short (10 characters minimum)")
    return pw


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m app.manage")
    sub = ap.add_subparsers(dest="cmd", required=True)
    cu = sub.add_parser("create-user")
    cu.add_argument("email")
    cu.add_argument("name")
    cu.add_argument("--admin", action="store_true")
    cu.add_argument("--farm", type=int)
    cu.add_argument("--role", choices=["owner", "manager", "viewer"], default="viewer")
    cu.add_argument("--language", choices=["fr", "ar", "en"], default="fr")
    sp = sub.add_parser("set-password")
    sp.add_argument("email")
    dk = sub.add_parser("device-key")
    dk.add_argument("farm_id", type=int)
    dk.add_argument("name")
    args = ap.parse_args(argv)

    init_db()
    with SessionLocal() as s:
        if args.cmd == "create-user":
            email = args.email.strip().lower()
            if s.scalars(select(User).where(User.email == email)).first():
                sys.exit(f"{email} already exists")
            user = User(email=email, name=args.name, password_hash=hash_password(_password()), is_admin=args.admin,
                        language=args.language, notify_channels=[], created_at=utcnow())
            s.add(user)
            s.flush()
            if args.farm is not None:
                if s.get(Farm, args.farm) is None:
                    sys.exit(f"farm {args.farm} not found")
                s.add(FarmMember(farm_id=args.farm, user_id=user.id, role=args.role, created_at=utcnow()))
            s.commit()
            print(f"user {email} created (id {user.id})")
        elif args.cmd == "set-password":
            user = s.scalars(select(User).where(User.email == args.email.strip().lower())).first()
            if user is None:
                sys.exit("no such user")
            user.password_hash = hash_password(_password())
            user.token_version += 1
            s.commit()
            print("password changed; existing sessions are signed out")
        elif args.cmd == "device-key":
            if s.get(Farm, args.farm_id) is None:
                sys.exit(f"farm {args.farm_id} not found")
            key = new_device_key()
            s.add(DeviceKey(farm_id=args.farm_id, name=args.name, key_hash=device_key_hash(key), prefix=key[:10],
                            created_at=utcnow()))
            s.commit()
            print(f"device key (shown once, put it in the controller's config.h): {key}")


if __name__ == "__main__":
    main()
