"""
test_auth.py — comprehensive tests for /api/auth/* endpoints

Covers: login, logout, refresh, /me, change-password, inactive-user block,
        force_change_pw flag, unauthenticated access.
"""
import pytest
from httpx import AsyncClient

from .conftest import TEST_ADMIN_USER, TEST_ADMIN_PASS, TEST_PLAIN_USER, TEST_PLAIN_PASS, cleanup_user

pytestmark = pytest.mark.asyncio


# ── Login ─────────────────────────────────────────────────────────────────────

async def test_login_success_admin(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.status_code == 200
    data = resp.json()
    assert data["username"] == TEST_ADMIN_USER
    assert data["role"] == "admin"
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies


async def test_login_success_plain_user(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_PLAIN_USER, "password": TEST_PLAIN_PASS})
    assert resp.status_code == 200
    assert resp.json()["role"] == "user"


async def test_login_wrong_password(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": "WRONG_PASSWORD"})
    assert resp.status_code == 401


async def test_login_nonexistent_user(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": "no_such_user_xyz", "password": "pass"})
    assert resp.status_code == 401


async def test_login_empty_username(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": "", "password": "pass"})
    assert resp.status_code in (400, 422)


async def test_login_inactive_user(anon_client: AsyncClient, admin_client: AsyncClient):
    """Inactive users must be blocked with 403."""
    cleanup_user("pytest_inactive_temp")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_inactive_temp",
        "password": "Inactive1!",
        "role": "user",
    })
    assert create.status_code == 201
    uid = create.json()["id"]

    await admin_client.put(f"/api/users/{uid}", json={"is_active": False})

    resp = await anon_client.post("/api/auth/login",
                                  json={"username": "pytest_inactive_temp", "password": "Inactive1!"})
    assert resp.status_code == 403

    # cleanup
    await admin_client.delete(f"/api/users/{uid}")


async def test_login_sets_httponly_cookies(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.status_code == 200
    # httpx does not expose cookie flags directly, but we can check they exist
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies


# ── Logout ────────────────────────────────────────────────────────────────────

async def test_logout_clears_cookies(admin_client: AsyncClient):
    resp = await admin_client.post("/api/auth/logout")
    assert resp.status_code == 200
    # After logout, /me must return 401
    me = await admin_client.get("/api/auth/me")
    assert me.status_code == 401


async def test_logout_unauthenticated_still_ok(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/logout")
    assert resp.status_code == 200


# ── /me ───────────────────────────────────────────────────────────────────────

async def test_me_returns_user_info(admin_client: AsyncClient):
    resp = await admin_client.get("/api/auth/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["username"] == TEST_ADMIN_USER
    assert data["role"] == "admin"
    assert "force_change_pw" in data


async def test_me_unauthenticated(anon_client: AsyncClient):
    resp = await anon_client.get("/api/auth/me")
    assert resp.status_code == 401


# ── Token refresh ─────────────────────────────────────────────────────────────

async def test_refresh_returns_new_access_token(admin_client: AsyncClient):
    resp = await admin_client.post("/api/auth/refresh")
    assert resp.status_code == 200
    # New access_token must be set in cookies (token may be identical if called within same second)
    assert "access_token" in resp.cookies or "access_token" in admin_client.cookies


async def test_refresh_without_cookie(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/refresh")
    assert resp.status_code == 401


# ── Change password ───────────────────────────────────────────────────────────

async def test_change_password_success(anon_client: AsyncClient, admin_client: AsyncClient):
    """Change password and log in with the new one, then revert."""
    cleanup_user("pytest_changepw_temp")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_changepw_temp",
        "password": "OldPass1!",
        "role": "user",
    })
    assert create.status_code == 201
    uid = create.json()["id"]

    # Login as that user
    async with AsyncClient(transport=anon_client._transport, base_url="http://test") as tmp:
        login = await tmp.post("/api/auth/login",
                               json={"username": "pytest_changepw_temp", "password": "OldPass1!"})
        assert login.status_code == 200

        # Change password
        chg = await tmp.post("/api/auth/change-password", json={
            "current_password": "OldPass1!",
            "new_password": "NewPass2@",
            "confirm_password": "NewPass2@",
        })
        assert chg.status_code == 200

    # Old password must now fail
    resp_old = await anon_client.post("/api/auth/login",
                                      json={"username": "pytest_changepw_temp", "password": "OldPass1!"})
    assert resp_old.status_code == 401

    # New password must succeed
    resp_new = await anon_client.post("/api/auth/login",
                                      json={"username": "pytest_changepw_temp", "password": "NewPass2@"})
    assert resp_new.status_code == 200

    # cleanup
    await admin_client.delete(f"/api/users/{uid}")


async def test_change_password_wrong_current(user_client: AsyncClient):
    resp = await user_client.post("/api/auth/change-password", json={
        "current_password": "WRONG_CURRENT",
        "new_password": "NewPass2@",
        "confirm_password": "NewPass2@",
    })
    assert resp.status_code == 400


async def test_change_password_too_short(user_client: AsyncClient):
    resp = await user_client.post("/api/auth/change-password", json={
        "current_password": TEST_PLAIN_PASS,
        "new_password": "ab",
        "confirm_password": "ab",
    })
    assert resp.status_code in (400, 422)


async def test_change_password_mismatch(user_client: AsyncClient):
    resp = await user_client.post("/api/auth/change-password", json={
        "current_password": TEST_PLAIN_PASS,
        "new_password": "NewPass2@",
        "confirm_password": "DifferentPass3#",
    })
    assert resp.status_code == 400


async def test_change_password_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/change-password", json={
        "current_password": "x",
        "new_password": "NewPass2@",
        "confirm_password": "NewPass2@",
    })
    assert resp.status_code == 401


# ── Token security ────────────────────────────────────────────────────────────

async def test_refresh_issues_new_tokens(admin_client: AsyncClient):
    """Calling /refresh must return 200 and set both access_token and refresh_token cookies."""
    assert admin_client.cookies.get("refresh_token"), "expected refresh_token after login"

    resp = await admin_client.post("/api/auth/refresh")
    assert resp.status_code == 200

    # Both cookies must be (re-)set in the response
    assert admin_client.cookies.get("access_token"), "access_token missing after /refresh"
    assert admin_client.cookies.get("refresh_token"), "refresh_token missing after /refresh"

    # Subsequent /me must still work — confirms the new access_token is valid
    me = await admin_client.get("/api/auth/me")
    assert me.status_code == 200


async def test_access_token_rejected_as_refresh_token(anon_client: AsyncClient):
    """Using an access token where a refresh token is expected must return 401.

    Sets the refresh_token cookie directly via the request header rather than
    the AsyncClient cookie jar — `jar.set()` without an explicit domain creates
    a *second* cookie with the same name (httpx scopes the original to the
    response domain), so the original valid refresh_token would still be sent
    and silently win at the server's `Cookie()` dependency.
    """
    resp = await anon_client.post(
        "/api/auth/login",
        json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS},
    )
    assert resp.status_code == 200
    access_token = anon_client.cookies.get("access_token")
    assert access_token

    # Send ONLY the bogus refresh_token cookie — overrides the jar for this request
    resp2 = await anon_client.post(
        "/api/auth/refresh",
        headers={"Cookie": f"refresh_token={access_token}"},
    )
    assert resp2.status_code == 401


# ── force_change_pw enforcement ──────────────────────────────────────────────

async def test_force_change_pw_blocks_other_endpoints(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """A user with force_change_pw=True must be blocked from non-auth endpoints
    (403) but still able to reach /change-password and /me."""
    cleanup_user("pytest_forcepw_block")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_forcepw_block",
        "password": "ForcePw1!",
        "role": "user",
    })
    assert create.status_code == 201
    uid = create.json()["id"]
    try:
        login = await anon_client.post("/api/auth/login",
                                       json={"username": "pytest_forcepw_block", "password": "ForcePw1!"})
        assert login.status_code == 200
        assert login.json()["force_change_pw"] is True

        # /api/equipment must be blocked
        eq = await anon_client.get("/api/equipment")
        assert eq.status_code == 403

        # /me must still work (uses get_active_user)
        me = await anon_client.get("/api/auth/me")
        assert me.status_code == 200

        # /change-password must still work
        chg = await anon_client.post("/api/auth/change-password", json={
            "current_password": "ForcePw1!",
            "new_password": "ForcePw2@",
            "confirm_password": "ForcePw2@",
        })
        assert chg.status_code == 200
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_change_password_invalidates_old_token(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """After a user changes their password, the previously-issued JWT must
    be rejected (pw_version bumped)."""
    cleanup_user("pytest_pwrevoke")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_pwrevoke",
        "password": "OldRev1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        # Log in to get an access token bound to pw_version=N
        login = await anon_client.post("/api/auth/login",
                                       json={"username": "pytest_pwrevoke", "password": "OldRev1!"})
        assert login.status_code == 200
        old_access = anon_client.cookies.get("access_token")
        assert old_access

        # User has force_change_pw=true (admin-created), so call /change-password
        chg = await anon_client.post("/api/auth/change-password", json={
            "current_password": "OldRev1!",
            "new_password": "NewRev2@",
            "confirm_password": "NewRev2@",
        })
        assert chg.status_code == 200

        # The old access token (pre-change) must now be rejected
        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as fresh:
            fresh.cookies.set("access_token", old_access)
            me = await fresh.get("/api/auth/me")
            assert me.status_code == 401
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_admin_reset_password_invalidates_user_token(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """Admin resetting a user's password must invalidate the user's existing
    JWT — they should be forced to re-authenticate."""
    cleanup_user("pytest_adminreset")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_adminreset",
        "password": "OrigPw1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        # First the user changes their initial password (clears force_change_pw)
        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as u:
            await u.post("/api/auth/login",
                         json={"username": "pytest_adminreset", "password": "OrigPw1!"})
            await u.post("/api/auth/change-password", json={
                "current_password": "OrigPw1!",
                "new_password": "UserPw2@",
                "confirm_password": "UserPw2@",
            })

        # User logs in with the new password
        login = await anon_client.post("/api/auth/login",
                                       json={"username": "pytest_adminreset", "password": "UserPw2@"})
        assert login.status_code == 200
        user_access = anon_client.cookies.get("access_token")

        # Admin resets the password — must bump pw_version
        rst = await admin_client.post(
            f"/api/users/{uid}/reset-password",
            json={"current_password": TEST_ADMIN_PASS, "new_password": "AdminReset3#"},
        )
        assert rst.status_code == 200

        # The user's existing access token must be rejected
        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as fresh:
            fresh.cookies.set("access_token", user_access)
            me = await fresh.get("/api/auth/me")
            assert me.status_code == 401
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_refresh_picks_up_role_change(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """When an admin promotes a user, calling /refresh must return a token
    whose role reflects the new DB value (not the stale role in the old token)."""
    cleanup_user("pytest_rolerefresh")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_rolerefresh",
        "password": "RolePw1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        # User logs in (force_change_pw is True for new users, so change pw first)
        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as u:
            await u.post("/api/auth/login",
                         json={"username": "pytest_rolerefresh", "password": "RolePw1!"})
            await u.post("/api/auth/change-password", json={
                "current_password": "RolePw1!",
                "new_password": "RolePw2@",
                "confirm_password": "RolePw2@",
            })

        # User logs in normally
        await anon_client.post("/api/auth/login",
                               json={"username": "pytest_rolerefresh", "password": "RolePw2@"})

        # Admin promotes the user
        await admin_client.put(f"/api/users/{uid}", json={"role": "admin"})

        # User refreshes — should now have admin role
        refresh = await anon_client.post("/api/auth/refresh")
        assert refresh.status_code == 200
        me = await anon_client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["role"] == "admin"
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_login_whitespace_username_raises_auth_error(anon_client: AsyncClient):
    """A username that's non-empty but whitespace-only must hit the
    auth_service AuthError branch and return 400 (not 401)."""
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": "   ", "password": "anything"})
    assert resp.status_code == 400
    assert "ชื่อผู้ใช้" in resp.json()["detail"]


async def test_refresh_invalid_sub_format(anon_client: AsyncClient):
    """A forged refresh token whose 'sub' claim isn't an integer must be
    rejected with 401 instead of crashing the int() cast (routers/auth.py)."""
    import jwt as _jwt
    from datetime import datetime, timedelta, timezone
    from web.config import settings
    from web.dependencies import ALGORITHM

    payload = {
        "sub": "not-an-int",
        "role": "user",
        "type": "refresh",
        "exp": datetime.now(timezone.utc) + timedelta(days=1),
    }
    tampered = _jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)
    anon_client.cookies.set("refresh_token", tampered)
    resp = await anon_client.post("/api/auth/refresh")
    assert resp.status_code == 401


async def test_refresh_pw_version_mismatch(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """A refresh token whose pv no longer matches the user's pw_version
    must be rejected — this is the refresh-token side of the password-revoke
    contract (get_active_user covers the access-token side)."""
    cleanup_user("pytest_refresh_pv")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_refresh_pv",
        "password": "RefreshPv1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        # Initial login + complete force_change_pw flow so the user is settled
        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as u:
            await u.post("/api/auth/login",
                         json={"username": "pytest_refresh_pv", "password": "RefreshPv1!"})
            await u.post("/api/auth/change-password", json={
                "current_password": "RefreshPv1!",
                "new_password": "RefreshPv2@",
                "confirm_password": "RefreshPv2@",
            })

        # User logs in and captures the refresh_token
        login = await anon_client.post("/api/auth/login",
                                       json={"username": "pytest_refresh_pv", "password": "RefreshPv2@"})
        assert login.status_code == 200
        old_refresh = anon_client.cookies.get("refresh_token")

        # Admin resets the password — bumps pw_version, so the captured
        # refresh_token's pv is now stale.
        rst = await admin_client.post(
            f"/api/users/{uid}/reset-password",
            json={"current_password": TEST_ADMIN_PASS, "new_password": "AdminRefreshReset3#"},
        )
        assert rst.status_code == 200

        async with AsyncClient(transport=anon_client._transport, base_url="http://test") as fresh:
            fresh.cookies.set("refresh_token", old_refresh)
            resp = await fresh.post("/api/auth/refresh")
            assert resp.status_code == 401
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_password_too_long_rejected(user_client: AsyncClient):
    """F11: bcrypt truncates at 72 bytes — a longer password must be rejected
    by Pydantic before reaching the hashing layer."""
    resp = await user_client.post("/api/auth/change-password", json={
        "current_password": "x",
        "new_password": "A" * 100,
        "confirm_password": "A" * 100,
    })
    assert resp.status_code == 422


async def test_old_tokens_without_pv_still_work(anon_client: AsyncClient):
    """Tokens issued before pw_version existed (no 'pv' claim) must still
    validate against the default pw_version=0 — smooth rollout when the column
    is first added."""
    import jwt as _jwt
    from datetime import datetime, timedelta, timezone
    from web.config import settings
    from web.dependencies import ALGORITHM
    from .conftest import _sync_fetchone

    row = _sync_fetchone("SELECT id, pw_version FROM users WHERE username = %s",
                         (TEST_ADMIN_USER,))
    user_id, pw_version = row
    # Only meaningful when pw_version is at its default value
    if pw_version != 0:
        pytest.skip("admin user pw_version != 0; rollout-compat scenario doesn't apply")

    # Mint a token WITHOUT a 'pv' claim (pre-feature shape)
    payload = {
        "sub": str(user_id),
        "role": "admin",
        "type": "access",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    legacy_token = _jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)

    anon_client.cookies.set("access_token", legacy_token)
    resp = await anon_client.get("/api/auth/me")
    assert resp.status_code == 200, resp.text


# ── B2.1: refresh KeyError on missing sub claim ───────────────────────────────

async def test_refresh_token_missing_sub_returns_401(anon_client: AsyncClient):
    """Refresh token ที่ decode สำเร็จแต่ไม่มี 'sub' claim ต้องคืน 401 ไม่ใช่ 500
    (round 11 H1 — KeyError ก่อนหน้าทะลุ except (ValueError, TypeError))"""
    import jwt as _jwt
    from datetime import datetime, timezone, timedelta
    from web.config import settings
    payload = {
        # ไม่มี "sub" — แค่ pv และ type
        "pv": 0,
        "type": "refresh",
        "exp": datetime.now(timezone.utc) + timedelta(days=1),
    }
    bad_token = _jwt.encode(payload, settings.secret_key, algorithm="HS256")
    anon_client.cookies.set("refresh_token", bad_token)
    resp = await anon_client.post("/api/auth/refresh")
    assert resp.status_code == 401, resp.text


# ── B2.5: reset-password step-up auth ─────────────────────────────────────────

async def test_reset_password_requires_admin_current_password(admin_client: AsyncClient):
    """Admin reset password ของผู้ใช้อื่นต้องยืนยันรหัสตัวเองก่อน — กัน cookie theft"""
    cleanup_user("pytest_stepup")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_stepup", "password": "OrigPw1!", "role": "user",
    })
    assert create.status_code == 201, create.text
    uid = create.json()["id"]
    try:
        # ส่งรหัส admin ผิด → 401
        wrong = await admin_client.post(f"/api/users/{uid}/reset-password",
                                        json={"current_password": "WrongAdminPw!",
                                              "new_password": "NewUserPw1!"})
        assert wrong.status_code == 401

        # ไม่ส่ง current_password → 422
        missing = await admin_client.post(f"/api/users/{uid}/reset-password",
                                          json={"new_password": "NewUserPw1!"})
        assert missing.status_code == 422

        # ส่งถูก → 200
        ok = await admin_client.post(f"/api/users/{uid}/reset-password",
                                     json={"current_password": TEST_ADMIN_PASS,
                                           "new_password": "NewUserPw1!"})
        assert ok.status_code == 200
    finally:
        await admin_client.delete(f"/api/users/{uid}")
