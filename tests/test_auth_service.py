"""
test_auth_service.py — unit tests for the small helpers in
services/auth_service.py and the password-hash compat layer in
database/queries.py. These cover validation edge cases and the legacy
pbkdf2 → bcrypt migration path that integration tests don't reliably hit.
"""
import hashlib
import os

import pytest

from web.database.queries import (
    _verify_pbkdf2, _PBKDF2_ITERS, hash_password, verify_password,
)
from web.services.auth_service import AuthError, validate_password_change

from .conftest import (
    _sync_exec, _sync_fetchone, _upsert_user, cleanup_user,
    TEST_PLAIN_USER,
)


# ── validate_password_change ─────────────────────────────────────────────────

def test_validate_password_empty_current_raises():
    """An empty current-password input must yield AuthError, not pass through."""
    with pytest.raises(AuthError, match="รหัสผ่านปัจจุบัน"):
        validate_password_change("", "Newpass1!", "Newpass1!")


def test_validate_password_new_too_short_raises():
    """A new password shorter than MIN_PASSWORD_LEN must raise AuthError."""
    with pytest.raises(AuthError, match="อย่างน้อย"):
        validate_password_change("current", "ab", "ab")


def test_validate_password_confirm_mismatch_raises():
    """new != confirm must raise AuthError so the route returns 400."""
    with pytest.raises(AuthError, match="ยืนยัน"):
        validate_password_change("current", "Newpass1!", "Different1@")


# ── verify_password legacy compat ────────────────────────────────────────────

def _make_pbkdf2_hash(password: str) -> str:
    """Build a pbkdf2-encoded hash in the format the legacy desktop app used."""
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _PBKDF2_ITERS)
    return f"pbkdf2:sha256:{_PBKDF2_ITERS}:{salt.hex()}:{key.hex()}"


def test_verify_password_accepts_legacy_pbkdf2():
    stored = _make_pbkdf2_hash("LegacyPw1!")
    assert verify_password(stored, "LegacyPw1!") is True
    assert verify_password(stored, "wrong-password") is False


def test_verify_password_malformed_pbkdf2_returns_false():
    """A truncated/corrupt pbkdf2 hash must not raise — verify returns False."""
    assert _verify_pbkdf2("pbkdf2:bad:format", "anything") is False
    assert _verify_pbkdf2("pbkdf2:sha256:not-a-number:abc:def", "x") is False


# ── pbkdf2 → bcrypt migration on successful login ────────────────────────────

@pytest.mark.asyncio
async def test_authenticate_pbkdf2_user_migrates_to_bcrypt(anon_client):
    """When a user whose password is still pbkdf2-encoded logs in successfully,
    their stored hash must be rewritten as bcrypt (starts with $2)."""
    username = "pytest_pbkdf2_user"
    password = "PbkdfMig1!"
    cleanup_user(username)
    try:
        # Insert the user with a legacy pbkdf2 hash directly via SQL
        legacy_hash = _make_pbkdf2_hash(password)
        _sync_exec(
            """
            INSERT INTO users (username, password, role, force_change_pw, is_active)
            VALUES (%s, %s, 'user', false, true)
            """,
            (username, legacy_hash),
        )
        before = _sync_fetchone("SELECT password FROM users WHERE username=%s",
                                (username,))[0]
        assert before.startswith("pbkdf2:")

        # Log in — should trigger the in-place migration to bcrypt
        resp = await anon_client.post("/api/auth/login",
                                      json={"username": username, "password": password})
        assert resp.status_code == 200, resp.text

        after = _sync_fetchone("SELECT password FROM users WHERE username=%s",
                               (username,))[0]
        assert after.startswith("$2"), \
            f"expected bcrypt hash after migration, got {after[:20]!r}"
        # And the new bcrypt hash must verify against the same password
        assert verify_password(after, password) is True
    finally:
        cleanup_user(username)
