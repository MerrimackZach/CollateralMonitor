"""Passwords and sign-in tokens (docs/security_plan.md, step 2). Standard library only: nothing extra to trust.

Passwords are never stored. A password is run through scrypt, a deliberately slow, memory-hungry hash, with a
random salt, so a stolen users table can't be reversed or checked against a list of common passwords cheaply.

A token proves who signed in, until it expires. It is the user's id, an expiry time and a fingerprint of their
password hash, signed with a secret key (HMAC-SHA256). Anyone can read a token, but no one can change it or make
one without the key. Changing a password changes the fingerprint, which cancels every token issued before.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

# scrypt settings (OWASP's minimum for scrypt): about 16 MB of memory per hash.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
SALT_BYTES = 16
MIN_PASSWORD_LENGTH = 12
TOKEN_HOURS = 8
TOKEN_VERSION = "v1"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password: str) -> str:
    """'scrypt$n$r$p$salt$hash'. The settings travel with the hash, so they can be raised later."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Passwords need at least {MIN_PASSWORD_LENGTH} characters")
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """True if the password matches. Compared in constant time, so timing reveals nothing."""
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        expected = _unb64(digest)
        got = _scrypt(password, _unb64(salt), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, expected)


# Checked against when an email is unknown, so a wrong email takes as long as a wrong password and
# nobody can find out which emails have accounts by timing the replies.
DUMMY_HASH = f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(b'0' * SALT_BYTES)}${_b64(b'0' * 32)}"


def fingerprint(password_hash: str) -> str:
    """A short digest of the stored hash: changes whenever the password does."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


class InvalidToken(Exception):
    """Missing, malformed, tampered with, or expired."""


@dataclass(frozen=True)
class TokenClaims:
    user_id: int
    expires_at: int  # Unix time
    password_fingerprint: str


def _sign(secret: str, message: str) -> str:
    return _b64(hmac.new(secret.encode(), message.encode(), hashlib.sha256).digest())


def make_token(user_id: int, password_hash: str, secret: str, *, hours: float = TOKEN_HOURS,
               now: float | None = None) -> tuple[str, int]:
    """A signed token and its expiry (Unix time)."""
    expires = int((now if now is not None else time.time()) + hours * 3600)
    payload = _b64(json.dumps({"sub": user_id, "exp": expires, "pwd": fingerprint(password_hash)},
                              separators=(",", ":")).encode())
    message = f"{TOKEN_VERSION}.{payload}"
    return f"{message}.{_sign(secret, message)}", expires


def read_token(token: str, secret: str, *, now: float | None = None) -> TokenClaims:
    """The token's claims, if it is genuine and not expired; InvalidToken otherwise."""
    try:
        version, payload, signature = token.split(".")
    except ValueError:
        raise InvalidToken("malformed") from None
    if version != TOKEN_VERSION or not hmac.compare_digest(signature, _sign(secret, f"{version}.{payload}")):
        raise InvalidToken("bad signature")
    try:
        data = json.loads(_unb64(payload))
        claims = TokenClaims(int(data["sub"]), int(data["exp"]), str(data["pwd"]))
    except (ValueError, KeyError, TypeError):
        raise InvalidToken("malformed") from None
    if claims.expires_at <= (now if now is not None else time.time()):
        raise InvalidToken("expired")
    return claims


class LoginLimiter:
    """At most `attempts` failed sign-ins per email in `window` seconds, then a wait (in memory, per process)."""

    def __init__(self, attempts: int = 5, window: float = 15 * 60):
        self.attempts, self.window = attempts, window
        self.failures: dict[str, list[float]] = {}

    def _recent(self, key: str, now: float) -> list[float]:
        kept = [t for t in self.failures.get(key, []) if now - t < self.window]
        self.failures[key] = kept
        return kept

    def wait_seconds(self, key: str, now: float | None = None) -> int:
        """0 if a sign-in may be tried now; otherwise how long until it may."""
        now = now if now is not None else time.time()
        recent = self._recent(key, now)
        if len(recent) < self.attempts:
            return 0
        return max(1, int(recent[0] + self.window - now) + 1)

    def failed(self, key: str, now: float | None = None) -> None:
        now = now if now is not None else time.time()
        self._recent(key, now).append(now)

    def succeeded(self, key: str) -> None:
        self.failures.pop(key, None)
