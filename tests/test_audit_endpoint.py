"""
test_audit_endpoint.py — backend tests for /api/admin/audit-log,
the new audit-log read/purge/export endpoints, plus the three audit hooks
that were previously missing (logout, change_password, refresh_fail).
"""
import json
from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient

from .conftest import (
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    audit_count, latest_audit,
    _sync_exec, _sync_fetchone,
    cleanup_user,
)

pytestmark = pytest.mark.asyncio


# ── List endpoint ────────────────────────────────────────────────────────────

async def test_audit_log_requires_admin(user_client: AsyncClient):
    resp = await user_client.get("/api/admin/audit-log")
    assert resp.status_code == 403


async def test_audit_log_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.get("/api/admin/audit-log")
    assert resp.status_code == 401


async def test_audit_log_returns_paginated_rows(admin_client: AsyncClient):
    resp = await admin_client.get("/api/admin/audit-log?limit=5")
    assert resp.status_code == 200
    body = resp.json()
    assert "rows" in body and "total" in body and "page" in body and "total_pages" in body
    assert isinstance(body["rows"], list)
    assert len(body["rows"]) <= 5


async def test_audit_log_filter_by_action(admin_client: AsyncClient):
    # admin_client just logged in → there's at least one login row in DB
    resp = await admin_client.get("/api/admin/audit-log?action=login&limit=20")
    assert resp.status_code == 200
    for row in resp.json()["rows"]:
        assert row["action"] == "login"


async def test_audit_log_filter_by_date_range_excludes_old(admin_client: AsyncClient):
    """A start_date in the future must return zero rows."""
    future = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    resp = await admin_client.get(f"/api/admin/audit-log?start_date={future}")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0


async def test_audit_log_detail_is_parsed_dict(admin_client: AsyncClient):
    """detail_json must be parsed to a dict (or null) before the response."""
    # Seed a row whose detail_json is a known object
    _sync_exec(
        "INSERT INTO audit_log (user_id, action, detail_json) "
        "VALUES (NULL, 'pytest_marker', %s)",
        (json.dumps({"k1": "v1", "n": 7}),),
    )
    try:
        resp = await admin_client.get("/api/admin/audit-log?action=pytest_marker&limit=1")
        assert resp.status_code == 200
        rows = resp.json()["rows"]
        assert len(rows) == 1
        assert rows[0]["detail"] == {"k1": "v1", "n": 7}
    finally:
        _sync_exec("DELETE FROM audit_log WHERE action = 'pytest_marker'")


# ── Audit hook gaps (G1, G2, G3) ─────────────────────────────────────────────

async def test_logout_writes_audit(anon_client: AsyncClient):
    """G1: /api/auth/logout must create an audit row for the session end."""
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.status_code == 200
    admin_id = _sync_fetchone("SELECT id FROM users WHERE username=%s",
                              (TEST_ADMIN_USER,))[0]
    before = audit_count()
    out = await anon_client.post("/api/auth/logout")
    assert out.status_code == 200
    assert audit_count() == before + 1
    row = latest_audit()
    assert row["action"] == "logout"
    assert row["user_id"] == admin_id


async def test_change_password_writes_audit(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    """G2: a user changing their own password must produce an audit row."""
    cleanup_user("pytest_audit_changepw")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_audit_changepw",
        "password": "Init1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        await anon_client.post("/api/auth/login",
                               json={"username": "pytest_audit_changepw", "password": "Init1!"})
        before = audit_count()
        chg = await anon_client.post("/api/auth/change-password", json={
            "current_password": "Init1!",
            "new_password": "Next2@",
            "confirm_password": "Next2@",
        })
        assert chg.status_code == 200
        # At least one new row, and the latest one is "change_password".
        assert audit_count() > before
        # Search by action to be tolerant of any extra rows created in between.
        listing = await admin_client.get(
            f"/api/admin/audit-log?action=change_password&user_id={uid}&limit=1"
        )
        assert listing.status_code == 200
        rows = listing.json()["rows"]
        assert rows and rows[0]["user_id"] == uid
    finally:
        await admin_client.delete(f"/api/users/{uid}")


async def test_refresh_fail_writes_audit(anon_client: AsyncClient):
    """G3: a bad refresh-token attempt must surface in the audit trail."""
    # No cookie at all is the simplest failure path.
    before = audit_count()
    resp = await anon_client.post("/api/auth/refresh")
    assert resp.status_code == 401
    assert audit_count() == before + 1
    row = latest_audit()
    assert row["action"] == "refresh_fail"
    detail = json.loads(row["detail_json"])
    assert detail.get("reason") == "missing_cookie"


# ── Purge ────────────────────────────────────────────────────────────────────

async def test_purge_requires_confirm_word(admin_client: AsyncClient):
    resp = await admin_client.post(
        "/api/admin/audit-log/purge",
        json={"confirm_word": "no", "older_than_days": 365},
    )
    assert resp.status_code == 400


async def test_purge_rejects_too_short_window(admin_client: AsyncClient):
    """older_than_days < 30 must be rejected at the schema layer (422)."""
    resp = await admin_client.post(
        "/api/admin/audit-log/purge",
        json={"confirm_word": "ยืนยัน", "older_than_days": 1},
    )
    assert resp.status_code == 422


async def test_purge_deletes_only_old_rows(admin_client: AsyncClient):
    """Seed one old row + one fresh row; purge with 30-day cutoff should
    delete only the old one, and audit the purge action itself."""
    # Old row: created_at 100 days ago
    _sync_exec(
        "INSERT INTO audit_log (user_id, action, created_at) "
        "VALUES (NULL, 'pytest_purge_old', NOW() - INTERVAL '100 days')"
    )
    _sync_exec(
        "INSERT INTO audit_log (user_id, action) VALUES (NULL, 'pytest_purge_fresh')"
    )
    try:
        resp = await admin_client.post(
            "/api/admin/audit-log/purge",
            json={"confirm_word": "ยืนยัน", "older_than_days": 30},
        )
        assert resp.status_code == 200
        # The fresh row must still exist; the old one must be gone.
        old = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'pytest_purge_old'"
        )[0]
        fresh = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE action = 'pytest_purge_fresh'"
        )[0]
        assert old == 0
        assert fresh == 1
        # Purge itself must be audited
        purge_audit = _sync_fetchone(
            "SELECT detail_json FROM audit_log WHERE action='audit_purge' "
            "ORDER BY id DESC LIMIT 1"
        )
        assert purge_audit is not None
        detail = json.loads(purge_audit[0])
        assert detail["older_than_days"] == 30
        assert detail["deleted"] >= 1
    finally:
        _sync_exec("DELETE FROM audit_log WHERE action IN ('pytest_purge_old', 'pytest_purge_fresh')")


# ── CSV export ───────────────────────────────────────────────────────────────

async def test_audit_export_returns_thai_filename(admin_client: AsyncClient):
    resp = await admin_client.get("/api/admin/audit-log/export")
    assert resp.status_code == 200
    disp = resp.headers.get("content-disposition", "")
    assert "UTF-8''" in disp
    # RFC 5987 encoded "บันทึก..." starts with %E0%B8...
    assert "%E0%B8" in disp


async def test_audit_export_requires_admin(user_client: AsyncClient):
    resp = await user_client.get("/api/admin/audit-log/export")
    assert resp.status_code == 403


async def test_audit_export_rejects_when_over_limit(admin_client: AsyncClient, monkeypatch):
    from web.config import settings
    monkeypatch.setattr(settings, "export_max_rows", 0)
    resp = await admin_client.get("/api/admin/audit-log/export")
    assert resp.status_code == 413


# ── B2.2: audit date validation ─────────────────────────────────────────────

async def test_audit_log_bad_date_returns_400(admin_client: AsyncClient):
    """malformed YYYY-MM-DD ใน start_date/end_date ต้องคืน 400 ไม่ใช่ 500
    (round 11 H2 — date.fromisoformat ValueError ก่อนหน้าทะลุไป 500)"""
    resp = await admin_client.get("/api/admin/audit-log?start_date=bad-date")
    assert resp.status_code == 400
    assert "start_date" in resp.json().get("detail", "")

    resp2 = await admin_client.get("/api/admin/audit-log?end_date=2026/05/17")
    assert resp2.status_code == 400


async def test_audit_export_bad_date_returns_400(admin_client: AsyncClient):
    """ตัว export endpoint ก็ต้อง validate date เหมือนกัน"""
    resp = await admin_client.get("/api/admin/audit-log/export?start_date=not-iso")
    assert resp.status_code == 400
