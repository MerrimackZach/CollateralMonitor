"""Passwords, tokens and the sign-in limit (app/security.py): standard library only, no database."""
import pytest

from app import security

SECRET = "a-test-signing-key"


def test_passwords_hash_and_verify():
    stored = security.hash_password("correct horse battery")
    assert stored.startswith("scrypt$16384$8$1$") and "correct" not in stored
    assert security.verify_password("correct horse battery", stored)
    assert not security.verify_password("correct horse batterY", stored)
    assert security.hash_password("correct horse battery") != stored  # a fresh salt every time


def test_short_passwords_and_broken_hashes():
    with pytest.raises(ValueError):
        security.hash_password("short")
    for broken in ("", "nonsense", "md5$1$2$3$aa$bb", "scrypt$x$8$1$aa$bb"):
        assert not security.verify_password("whatever-password", broken)
    assert not security.verify_password("anything-at-all", security.DUMMY_HASH)


def test_tokens_round_trip():
    stored = security.hash_password("a long enough password")
    token, expires = security.make_token(7, stored, SECRET, now=1_000_000)
    claims = security.read_token(token, SECRET, now=1_000_000 + 60)
    assert claims == security.TokenClaims(7, expires, security.fingerprint(stored))
    assert expires == 1_000_000 + 8 * 3600


def test_tokens_refused():
    stored = security.hash_password("a long enough password")
    token, expires = security.make_token(7, stored, SECRET, now=1_000_000)
    version, payload, signature = token.split(".")
    forged = security.make_token(1, stored, SECRET)[0].split(".")[1]  # someone else's payload, old signature
    for bad in ("", "abc", f"{version}.{forged}.{signature}", f"v2.{payload}.{signature}", token + "x"):
        with pytest.raises(security.InvalidToken):
            security.read_token(bad, SECRET, now=1_000_000)
    with pytest.raises(security.InvalidToken):
        security.read_token(token, "another-key", now=1_000_000)  # signed with a different key
    with pytest.raises(security.InvalidToken):
        security.read_token(token, SECRET, now=expires)  # expired


def test_new_password_new_fingerprint():
    a, b = security.hash_password("first password here"), security.hash_password("second password here")
    assert security.fingerprint(a) != security.fingerprint(b) and len(security.fingerprint(a)) == 16


def test_sign_in_limit():
    limit = security.LoginLimiter(attempts=3, window=60)
    for t in (0, 1, 2):
        assert limit.wait_seconds("a@x", now=t) == 0
        limit.failed("a@x", now=t)
    assert limit.wait_seconds("a@x", now=3) == 58  # until the first failure is a minute old
    assert limit.wait_seconds("b@x", now=3) == 0  # per email
    assert limit.wait_seconds("a@x", now=61) == 0  # the window has passed
    limit.failed("a@x", now=61)
    limit.succeeded("a@x")
    assert limit.failures.get("a@x") is None
