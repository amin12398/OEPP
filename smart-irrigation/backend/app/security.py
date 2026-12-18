"""Passwords, session tokens and device keys (standard library only)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque

from .config import settings

# scrypt parameters (RFC 7914 recommendation for interactive logins).
_N, _R, _P = 2**14, 8, 1
DEVICE_KEY_PREFIX = "dk_"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc.hex(), digest)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: str) -> str:
    return _b64(hmac.new(settings.secret_key.encode(), payload.encode(), hashlib.sha256).digest())


def issue_token(user_id: int, token_version: int, ttl_hours: int | None = None) -> str:
    """Signed, stateless session token: base64(json).signature."""
    exp = int(time.time()) + 3600 * (ttl_hours or settings.token_ttl_hours)
    payload = _b64(json.dumps({"uid": user_id, "tv": token_version, "exp": exp}, separators=(",", ":")).encode())
    return f"{payload}.{_sign(payload)}"


def read_token(token: str) -> dict | None:
    """Payload of a valid, unexpired token, else None."""
    try:
        payload, sig = token.split(".")
    except ValueError:
        return None
    if not hmac.compare_digest(sig, _sign(payload)):
        return None
    try:
        data = json.loads(_unb64(payload))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("exp", 0) < time.time():
        return None
    return data


def new_device_key() -> str:
    return DEVICE_KEY_PREFIX + secrets.token_urlsafe(24)


def device_key_hash(key: str) -> str:
    # Keys are long random strings, so a fast hash is enough (no dictionary attack possible).
    return hashlib.sha256(key.encode()).hexdigest()


class LoginThrottle:
    """At most `limit` failed logins per key (email + client address) in `window_s` seconds."""

    def __init__(self, limit: int = 8, window_s: int = 900) -> None:
        self.limit, self.window_s = limit, window_s
        self.failures: dict[str, deque] = defaultdict(deque)

    def _trim(self, key: str) -> deque:
        q = self.failures[key]
        cutoff = time.monotonic() - self.window_s
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        return len(self._trim(key)) >= self.limit

    def fail(self, key: str) -> None:
        self._trim(key).append(time.monotonic())

    def reset(self, key: str) -> None:
        self.failures.pop(key, None)


login_throttle = LoginThrottle()
