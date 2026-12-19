"""Admin password hashing and signed session cookies."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

COOKIE = "leaf_session"
SESSION_TTL = 30 * 24 * 3600

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
    except ValueError:
        return False
    actual = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return hmac.compare_digest(actual, expected)


def make_token(secret: str, password_hash: str) -> str:
    """Token bound to the current password hash, so changing it logs everyone out."""
    expires = int(time.time()) + SESSION_TTL
    nonce = secrets.token_hex(8)
    payload = f"{expires}.{nonce}"
    sig = hmac.new(secret.encode(), f"{payload}.{password_hash}".encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def check_token(token: str | None, secret: str, password_hash: str | None) -> bool:
    if not token or not password_hash:
        return False
    try:
        expires_s, nonce, sig = token.split(".")
        expires = int(expires_s)
    except ValueError:
        return False
    if expires < time.time():
        return False
    payload = f"{expires_s}.{nonce}"
    expected = hmac.new(secret.encode(), f"{payload}.{password_hash}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


class LoginThrottle:
    """Tiny per-client failure counter to slow down brute force attempts."""

    def __init__(self, max_failures: int = 5, window: float = 300.0):
        self.max_failures = max_failures
        self.window = window
        self._fails: dict[str, list[float]] = {}

    def blocked(self, client: str) -> bool:
        now = time.monotonic()
        fails = [t for t in self._fails.get(client, []) if now - t < self.window]
        self._fails[client] = fails
        return len(fails) >= self.max_failures

    def fail(self, client: str) -> None:
        self._fails.setdefault(client, []).append(time.monotonic())

    def reset(self, client: str) -> None:
        self._fails.pop(client, None)
