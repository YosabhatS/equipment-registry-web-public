"""
test_users.py — comprehensive tests for /api/users/* endpoints

Covers: CRUD, role validation, self-guard, active/inactive toggle,
        password reset, permission enforcement (admin-only).
"""
import pytest
from httpx import AsyncClient

from .conftest import TEST_ADMIN_USER, TEST_ADMIN_PASS, TEST_PLAIN_USER, cleanup_user

pytestmark = pytest.mark.asyncio

_TEMP_PREFIX = "pytest_tmp_"


async def _make_user(admin_client: AsyncClient, suffix: str = "001", role: str = "user") -> dict:
    username = f"{_TEMP_PREFIX}{suffix}"
    cleanup_user(username)  # hard-delete any leftover from a previous test run
    resp = await admin_client.post("/api/users", json={
        "username": username,
        "password": "TmpPass1!",
        "role": role,
        "display_name": f"Tmp User {suffix}",
    })
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _delete_user(admin_client: AsyncClient, uid: int) -> None:
    await admin_client.delete(f"/api/users/{uid}")


# ── List ──────────────────────────────────────────────────────────────────────

async def test_list_users_admin_sees_all(admin_client: AsyncClient):
    resp = await admin_client.get("/api/users")
    assert resp.status_code == 200
    users = resp.json()
    assert isinstance(users, list)
    assert any(u["username"] == TEST_ADMIN_USER for u in users)


async def test_list_users_forbidden_for_non_admin(user_client: AsyncClient):
    resp = await user_client.get("/api/users")
    assert resp.status_code == 403


async def test_list_users_forbidden_for_anon(anon_client: AsyncClient):
    resp = await anon_client.get("/api/users")
    assert resp.status_code == 401


# ── Create ────────────────────────────────────────────────────────────────────

async def test_create_user_success(admin_client: AsyncClient):
    user = await _make_user(admin_client, "CREATE")
    try:
        assert user["username"] == f"{_TEMP_PREFIX}CREATE"
        assert user["role"] == "user"
        assert user["is_active"] is True
        assert user["force_change_pw"] is True
    finally:
        await _delete_user(admin_client, user["id"])


async def test_create_admin_user(admin_client: AsyncClient):
    user = await _make_user(admin_client, "CADMIN", role="admin")
    try:
        assert user["role"] == "admin"
    finally:
        await _delete_user(admin_client, user["id"])


async def test_create_user_duplicate_username(admin_client: AsyncClient):
    user = await _make_user(admin_client, "DUP")
    try:
        resp = await admin_client.post("/api/users", json={
            "username": f"{_TEMP_PREFIX}DUP",
            "password": "Another1!",
            "role": "user",
        })
        assert resp.status_code == 400
    finally:
        await _delete_user(admin_client, user["id"])


async def test_create_user_invalid_role(admin_client: AsyncClient):
    resp = await admin_client.post("/api/users", json={
        "username": f"{_TEMP_PREFIX}BADROLE",
        "password": "Pass1!",
        "role": "superuser",
    })
    assert resp.status_code == 400


async def test_create_user_forbidden_for_non_admin(user_client: AsyncClient):
    resp = await user_client.post("/api/users", json={
        "username": f"{_TEMP_PREFIX}NONADMIN",
        "password": "Pass1!",
        "role": "user",
    })
    assert resp.status_code == 403


# ── Read ──────────────────────────────────────────────────────────────────────

async def test_get_user_by_id(admin_client: AsyncClient):
    user = await _make_user(admin_client, "GETID")
    try:
        resp = await admin_client.get(f"/api/users/{user['id']}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["username"] == f"{_TEMP_PREFIX}GETID"
        assert "role" in data
        assert "is_active" in data
        assert "force_change_pw" in data
    finally:
        await _delete_user(admin_client, user["id"])


async def test_get_nonexistent_user(admin_client: AsyncClient):
    resp = await admin_client.get("/api/users/999999999")
    assert resp.status_code == 404


# ── Update ────────────────────────────────────────────────────────────────────

async def test_update_display_name(admin_client: AsyncClient):
    user = await _make_user(admin_client, "UPD1")
    try:
        resp = await admin_client.put(f"/api/users/{user['id']}",
                                      json={"display_name": "ชื่อใหม่มาก"})
        assert resp.status_code == 200
        assert resp.json()["display_name"] == "ชื่อใหม่มาก"
    finally:
        await _delete_user(admin_client, user["id"])


async def test_update_role_to_admin(admin_client: AsyncClient):
    user = await _make_user(admin_client, "UPD2")
    try:
        resp = await admin_client.put(f"/api/users/{user['id']}", json={"role": "admin"})
        assert resp.status_code == 200
        assert resp.json()["role"] == "admin"
    finally:
        await _delete_user(admin_client, user["id"])


async def test_deactivate_user(admin_client: AsyncClient):
    user = await _make_user(admin_client, "DEACT")
    try:
        resp = await admin_client.put(f"/api/users/{user['id']}", json={"is_active": False})
        assert resp.status_code == 200
        assert resp.json()["is_active"] is False
    finally:
        await _delete_user(admin_client, user["id"])


async def test_reactivate_user(admin_client: AsyncClient):
    user = await _make_user(admin_client, "REACT")
    try:
        await admin_client.put(f"/api/users/{user['id']}", json={"is_active": False})
        resp = await admin_client.put(f"/api/users/{user['id']}", json={"is_active": True})
        assert resp.status_code == 200
        assert resp.json()["is_active"] is True
    finally:
        await _delete_user(admin_client, user["id"])


async def test_cannot_edit_self(admin_client: AsyncClient):
    """Admin must not be able to deactivate their own account."""
    me = await admin_client.get("/api/auth/me")
    my_id = me.json()["id"]
    resp = await admin_client.put(f"/api/users/{my_id}", json={"is_active": False})
    assert resp.status_code == 400


async def test_update_forbidden_for_non_admin(user_client: AsyncClient, admin_client: AsyncClient):
    user = await _make_user(admin_client, "FRBUPD")
    try:
        resp = await user_client.put(f"/api/users/{user['id']}", json={"role": "admin"})
        assert resp.status_code == 403
    finally:
        await _delete_user(admin_client, user["id"])


# ── Reset password ────────────────────────────────────────────────────────────

async def test_reset_password_success(admin_client: AsyncClient):
    user = await _make_user(admin_client, "RSTPW")
    try:
        resp = await admin_client.post(f"/api/users/{user['id']}/reset-password",
                                       json={"current_password": TEST_ADMIN_PASS,
                                             "new_password": "NewResetPass1!"})
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        # Verify force_change_pw is set
        detail = await admin_client.get(f"/api/users/{user['id']}")
        assert detail.json()["force_change_pw"] is True
    finally:
        await _delete_user(admin_client, user["id"])


async def test_reset_password_too_short(admin_client: AsyncClient):
    user = await _make_user(admin_client, "RSTSHRT")
    try:
        resp = await admin_client.post(f"/api/users/{user['id']}/reset-password",
                                       json={"current_password": TEST_ADMIN_PASS,
                                             "new_password": "ab"})
        assert resp.status_code in (400, 422)
    finally:
        await _delete_user(admin_client, user["id"])


async def test_cannot_reset_own_password_here(admin_client: AsyncClient):
    """Admin should use /auth/change-password for their own password."""
    me = await admin_client.get("/api/auth/me")
    my_id = me.json()["id"]
    resp = await admin_client.post(f"/api/users/{my_id}/reset-password",
                                   json={"current_password": TEST_ADMIN_PASS,
                                         "new_password": "NewPass99!"})
    assert resp.status_code == 400


async def test_reset_password_forbidden_for_non_admin(user_client: AsyncClient, admin_client: AsyncClient):
    user = await _make_user(admin_client, "FRBRSTPW")
    try:
        resp = await user_client.post(f"/api/users/{user['id']}/reset-password",
                                      json={"current_password": TEST_ADMIN_PASS,
                                            "new_password": "NewPass99!"})
        assert resp.status_code == 403
    finally:
        await _delete_user(admin_client, user["id"])


# ── Delete (soft) ─────────────────────────────────────────────────────────────

async def test_soft_delete_deactivates(admin_client: AsyncClient):
    user = await _make_user(admin_client, "SDEL")
    resp = await admin_client.delete(f"/api/users/{user['id']}")
    assert resp.status_code == 200
    # Should still be in DB but inactive
    detail = await admin_client.get(f"/api/users/{user['id']}")
    assert detail.status_code == 200
    assert detail.json()["is_active"] is False


async def test_cannot_delete_self(admin_client: AsyncClient):
    me = await admin_client.get("/api/auth/me")
    resp = await admin_client.delete(f"/api/users/{me.json()['id']}")
    assert resp.status_code == 400


async def test_delete_nonexistent_user(admin_client: AsyncClient):
    resp = await admin_client.delete("/api/users/999999999")
    assert resp.status_code == 404


async def test_delete_forbidden_for_non_admin(user_client: AsyncClient, admin_client: AsyncClient):
    user = await _make_user(admin_client, "FRBDEL")
    try:
        resp = await user_client.delete(f"/api/users/{user['id']}")
        assert resp.status_code == 403
    finally:
        await _delete_user(admin_client, user["id"])


# ── User list pagination ──────────────────────────────────────────────────────

async def test_list_users_pagination(admin_client: AsyncClient):
    """GET /api/users must respect limit query parameter — returns a plain list."""
    r1 = await admin_client.get("/api/users?page=0&limit=1")
    assert r1.status_code == 200
    data = r1.json()
    assert isinstance(data, list)
    assert len(data) <= 1

    # page=1 with limit=1 skips the first user
    r2 = await admin_client.get("/api/users?page=1&limit=1")
    assert r2.status_code == 200
    assert isinstance(r2.json(), list)


# Reset-database tests live in tests/test_reset_db.py (two-step hardened flow).


# ── B2.3: locations admin-gate + maxlen ──────────────────────────────────────

async def test_create_location_requires_admin(user_client: AsyncClient):
    """non-admin POST /api/locations ต้องคืน 403"""
    resp = await user_client.post("/api/locations", json={"building": "อาคารทดสอบ"})
    assert resp.status_code == 403


async def test_create_location_admin_ok(admin_client: AsyncClient):
    """admin POST /api/locations ต้อง 200"""
    from .conftest import _sync_exec
    _sync_exec("DELETE FROM location WHERE building = 'PYTEST_LOC_OK'")
    try:
        resp = await admin_client.post("/api/locations", json={"building": "PYTEST_LOC_OK"})
        assert resp.status_code == 200
        assert resp.json()["building"] == "PYTEST_LOC_OK"
    finally:
        _sync_exec("DELETE FROM location WHERE building = 'PYTEST_LOC_OK'")


async def test_create_location_long_building_rejected(admin_client: AsyncClient):
    """building ยาวเกิน max_length=100 → 422 (กัน pollution lookup table)"""
    long_name = "X" * 200
    resp = await admin_client.post("/api/locations", json={"building": long_name})
    assert resp.status_code == 422


async def test_create_location_empty_building_rejected(admin_client: AsyncClient):
    """building ว่าง → 422 (min_length=1)"""
    resp = await admin_client.post("/api/locations", json={"building": ""})
    assert resp.status_code == 422
