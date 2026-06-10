"""
test_reset_db.py — defense-in-depth tests for the two-step reset-database flow.

Covers: kill-switch, role check, password re-auth, two-step token, cool-down,
TTL/expiry, phrase mismatch, count race, IP binding, snapshot creation,
atomic rollback on snapshot failure, fail-loud audit logging.
"""
import gzip
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from web.config import settings

from .conftest import (
    audit_count, latest_audit,
    _sync_exec, _sync_fetchone,
    cleanup_equipment, TEST_ADMIN_USER, TEST_ADMIN_PASS, TEST_PLAIN_USER, TEST_PLAIN_PASS,
)

pytestmark = pytest.mark.asyncio

REQUIRED_PHRASE = "ลบฐานข้อมูลครุภัณฑ์ทั้งหมด"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _admin_id() -> int:
    return _sync_fetchone("SELECT id FROM users WHERE username = %s", (TEST_ADMIN_USER,))[0]


def _cleanup_requests():
    _sync_exec("DELETE FROM reset_db_requests")


async def _seed_equipment(client: AsyncClient, n: int) -> list[str]:
    regnos = []
    for i in range(n):
        rn = f"PYTEST-RDB-{i:03d}"
        await client.post("/api/equipment", json={
            "registration_no": rn,
            "name": f"ครุภัณฑ์ทดสอบ reset-db {i}",
            "quantity": 1, "unit": "เครื่อง", "unit_price": 100,
            "fiscal_year": 2568,
        })
        regnos.append(rn)
    return regnos


@pytest.fixture(autouse=True)
def _clean_reset_requests():
    """Each test gets a fresh reset_db_requests table — no leakage between tests."""
    _cleanup_requests()
    yield
    _cleanup_requests()


# ── 1-5: /request guards ──────────────────────────────────────────────────────

async def test_request_requires_admin(user_client: AsyncClient):
    resp = await user_client.post("/api/users/admin/reset-database/request",
                                  json={"current_password": TEST_PLAIN_PASS,
                                        "reason": "trying to escalate"})
    assert resp.status_code == 403


async def test_request_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.post("/api/users/admin/reset-database/request",
                                  json={"current_password": "x", "reason": "anonymous attempt"})
    assert resp.status_code == 401


async def test_request_wrong_password(admin_client: AsyncClient):
    before = audit_count()
    resp = await admin_client.post("/api/users/admin/reset-database/request",
                                   json={"current_password": "WRONG_PASSWORD_999",
                                         "reason": "checking the lockout"})
    assert resp.status_code == 401
    # No audit row for the failed password (intentional — see service).
    assert audit_count() == before


async def test_request_short_reason_rejected(admin_client: AsyncClient):
    resp = await admin_client.post("/api/users/admin/reset-database/request",
                                   json={"current_password": TEST_ADMIN_PASS, "reason": "short"})
    assert resp.status_code == 422   # Pydantic min_length=10


async def test_request_disabled_when_off(admin_client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "allow_reset_db", False)
    resp = await admin_client.post("/api/users/admin/reset-database/request",
                                   json={"current_password": TEST_ADMIN_PASS,
                                         "reason": "feature-flag-off test"})
    assert resp.status_code == 503


# ── 6: /request happy path ────────────────────────────────────────────────────

async def test_request_success_returns_token_and_audit(admin_client: AsyncClient):
    regnos = await _seed_equipment(admin_client, 3)
    try:
        before = audit_count()
        resp = await admin_client.post("/api/users/admin/reset-database/request",
                                       json={"current_password": TEST_ADMIN_PASS,
                                             "reason": "regression test for happy path"})
        assert resp.status_code == 201, resp.text
        payload = resp.json()
        assert len(payload["token"]) >= 20
        assert payload["expected_count"] >= 3
        assert "not_before_at" in payload and "expires_at" in payload

        # Row exists in reset_db_requests with hashed token
        token_hash = hashlib.sha256(payload["token"].encode()).hexdigest()
        row = _sync_fetchone(
            "SELECT admin_user_id, status FROM reset_db_requests WHERE token_hash=%s",
            (token_hash,),
        )
        assert row is not None
        assert row[0] == _admin_id()
        assert row[1] == "pending"

        # Audit log got a reset_db_request row
        assert audit_count() == before + 1
        audit = latest_audit()
        assert audit["action"] == "reset_db_request"
        detail = json.loads(audit["detail_json"])
        assert detail["reason"] == "regression test for happy path"
        assert detail["expected_count"] >= 3
    finally:
        for rn in regnos:
            cleanup_equipment(rn)


# ── 7-11: /execute guards ─────────────────────────────────────────────────────

async def test_execute_invalid_token(admin_client: AsyncClient):
    resp = await admin_client.post("/api/users/admin/reset-database/execute",
                                   json={"token": "nonexistent-token-xxxxxxxxxxxxxxx",
                                         "confirm_phrase": REQUIRED_PHRASE,
                                         "expected_count": 0})
    assert resp.status_code == 404


async def test_execute_before_cooldown(admin_client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "reset_db_cooldown_seconds", 60)
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "cooldown test scenario"})
    assert r1.status_code == 201
    p = r1.json()
    before = audit_count()
    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 425
    # Status flipped to cancelled + reset_db_blocked audit row
    th = hashlib.sha256(p["token"].encode()).hexdigest()
    status = _sync_fetchone("SELECT status FROM reset_db_requests WHERE token_hash=%s", (th,))[0]
    assert status == "cancelled"
    assert audit_count() == before + 1
    assert latest_audit()["action"] == "reset_db_blocked"


async def test_execute_expired_token(admin_client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "reset_db_token_ttl_seconds", 1)
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "expiry test scenario"})
    assert r1.status_code == 201
    p = r1.json()
    time.sleep(2)
    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 410


async def test_execute_wrong_phrase(admin_client: AsyncClient):
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "wrong-phrase test scenario"})
    p = r1.json()
    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": "ลบทันที",
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 400
    th = hashlib.sha256(p["token"].encode()).hexdigest()
    status = _sync_fetchone("SELECT status FROM reset_db_requests WHERE token_hash=%s", (th,))[0]
    assert status == "cancelled"


async def test_execute_count_mismatch(admin_client: AsyncClient):
    regnos = await _seed_equipment(admin_client, 2)
    try:
        r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                     json={"current_password": TEST_ADMIN_PASS,
                                           "reason": "count-mismatch race test"})
        p = r1.json()
        # Race: add one more equipment between request and execute
        await admin_client.post("/api/equipment", json={
            "registration_no": "PYTEST-RDB-RACE",
            "name": "race", "quantity": 1, "unit": "เครื่อง",
            "unit_price": 1, "fiscal_year": 2568,
        })
        r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                     json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                           "expected_count": p["expected_count"]})
        assert r2.status_code == 409
        # Equipment is STILL there (no snapshot, no delete)
        total = _sync_fetchone("SELECT COUNT(*) FROM equipment")[0]
        assert total >= 3
    finally:
        for rn in regnos + ["PYTEST-RDB-RACE"]:
            cleanup_equipment(rn)


# ── 12: full happy path with snapshot verification ────────────────────────────

async def test_execute_happy_path(admin_client: AsyncClient, tmp_backup_dir):
    regnos = await _seed_equipment(admin_client, 4)
    try:
        r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                     json={"current_password": TEST_ADMIN_PASS,
                                           "reason": "happy-path full end-to-end test"})
        assert r1.status_code == 201, r1.text
        p = r1.json()
        before_audit = audit_count()
        before_users = _sync_fetchone("SELECT COUNT(*) FROM users")[0]

        r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                     json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                           "expected_count": p["expected_count"]})
        assert r2.status_code == 200, r2.text
        result = r2.json()
        assert result["deleted"] == p["expected_count"]
        assert result["snapshot_path"].endswith(".json.gz")

        # Equipment + history cleared
        assert _sync_fetchone("SELECT COUNT(*) FROM equipment")[0] == 0
        assert _sync_fetchone("SELECT COUNT(*) FROM equipment_location_history")[0] == 0

        # Snapshot file exists, gzipped, parseable, contains expected rows
        snap_files = list(tmp_backup_dir.glob("reset_db_*.json.gz"))
        assert len(snap_files) == 1
        with gzip.open(snap_files[0], "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        assert "equipment" in data
        assert "equipment_location_history" in data
        assert len(data["equipment"]) == p["expected_count"]

        # Audit + request status updated; audit row carries full forensic detail.
        # Note: reset_database() also purges audit rows with entity='equipment'
        # (round 11 M3), so audit_count is not before_audit + 1 — assert by latest.
        audit = latest_audit()
        assert audit["action"] == "reset_db_execute"
        detail = json.loads(audit["detail_json"])
        assert detail["before_count"] == p["expected_count"]
        assert detail["snapshot_path"] == result["snapshot_path"]
        assert detail["reason"] == "happy-path full end-to-end test"
        th = hashlib.sha256(p["token"].encode()).hexdigest()
        row = _sync_fetchone(
            "SELECT status, snapshot_path, before_count FROM reset_db_requests WHERE token_hash=%s",
            (th,),
        )
        assert row[0] == "executed"
        assert row[1] == result["snapshot_path"]
        assert row[2] == p["expected_count"]

        # users, audit_log, reset_db_requests intentionally NOT cleared
        assert _sync_fetchone("SELECT COUNT(*) FROM users")[0] == before_users
        assert _sync_fetchone("SELECT COUNT(*) FROM reset_db_requests WHERE token_hash=%s",
                              (th,))[0] is not None
    finally:
        for rn in regnos:
            cleanup_equipment(rn)


# ── 13: snapshot failure rolls back deletion ──────────────────────────────────

async def test_execute_snapshot_failure_rolls_back(admin_client: AsyncClient, monkeypatch):
    regnos = await _seed_equipment(admin_client, 3)
    try:
        r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                     json={"current_password": TEST_ADMIN_PASS,
                                           "reason": "snapshot-fail rollback test"})
        p = r1.json()

        # Make snapshot raise: monkeypatch the symbol the service *uses*
        from web.services import reset_db_service
        async def _boom(_db):
            raise RuntimeError("simulated snapshot failure")
        monkeypatch.setattr(reset_db_service.db_queries, "dump_equipment_snapshot", _boom)

        r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                     json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                           "expected_count": p["expected_count"]})
        assert r2.status_code == 500
        # Equipment untouched
        assert _sync_fetchone("SELECT COUNT(*) FROM equipment")[0] >= 3
        # Request status flipped to cancelled, blocked-audit recorded
        th = hashlib.sha256(p["token"].encode()).hexdigest()
        status_row = _sync_fetchone(
            "SELECT status, cancel_reason FROM reset_db_requests WHERE token_hash=%s",
            (th,),
        )
        assert status_row[0] == "cancelled"
        assert status_row[1] == "snapshot_fail"
        assert latest_audit()["action"] == "reset_db_blocked"
    finally:
        for rn in regnos:
            cleanup_equipment(rn)


# ── 14: IP binding ────────────────────────────────────────────────────────────

async def test_execute_ip_mismatch(admin_client: AsyncClient):
    # Create a request normally then forge a different client_ip in the row
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "ip-binding regression test"})
    p = r1.json()
    th = hashlib.sha256(p["token"].encode()).hexdigest()
    _sync_exec("UPDATE reset_db_requests SET client_ip=%s WHERE token_hash=%s",
               ("8.8.8.8", th))

    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 403


# ── 15: kill-switch blocks /execute too (not just /request) ───────────────────

async def test_execute_disabled_when_off(admin_client: AsyncClient, monkeypatch):
    """Toggling ALLOW_RESET_DB=false after a valid /request must still block /execute."""
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "kill-switch on execute test"})
    assert r1.status_code == 201
    p = r1.json()
    monkeypatch.setattr(settings, "allow_reset_db", False)
    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 503


# ── 16: admin who didn't create the request cannot execute it ─────────────────

async def test_execute_admin_mismatch(admin_client: AsyncClient):
    """If the request row's admin_user_id is forged to a different user, the
    real admin's /execute must be rejected with 403 — even though the token
    is valid and the phrase/count are correct."""
    r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                 json={"current_password": TEST_ADMIN_PASS,
                                       "reason": "admin-mismatch attack test"})
    p = r1.json()
    th = hashlib.sha256(p["token"].encode()).hexdigest()
    # Forge ownership to a different real user (plain user) so FK still passes
    other_uid = _sync_fetchone("SELECT id FROM users WHERE username=%s",
                               (TEST_PLAIN_USER,))[0]
    _sync_exec("UPDATE reset_db_requests SET admin_user_id=%s WHERE token_hash=%s",
               (other_uid, th))

    r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                 json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                       "expected_count": p["expected_count"]})
    assert r2.status_code == 403
    row = _sync_fetchone(
        "SELECT status, cancel_reason FROM reset_db_requests WHERE token_hash=%s",
        (th,),
    )
    assert row[0] == "cancelled"
    assert row[1] == "admin_mismatch"


# ── 17: replay attack — same token after successful execute ───────────────────

async def test_execute_token_replay(admin_client: AsyncClient, tmp_backup_dir):
    """After a successful /execute, replaying the same token must fail with
    409 (status_invalid) — the status check fires before count comparison,
    so it doesn't matter that equipment is now empty."""
    regnos = await _seed_equipment(admin_client, 2)
    try:
        r1 = await admin_client.post("/api/users/admin/reset-database/request",
                                     json={"current_password": TEST_ADMIN_PASS,
                                           "reason": "replay-attack regression test"})
        p = r1.json()
        r2 = await admin_client.post("/api/users/admin/reset-database/execute",
                                     json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                           "expected_count": p["expected_count"]})
        assert r2.status_code == 200, r2.text

        # Replay with the same token
        r3 = await admin_client.post("/api/users/admin/reset-database/execute",
                                     json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                           "expected_count": p["expected_count"]})
        assert r3.status_code == 409
        th = hashlib.sha256(p["token"].encode()).hexdigest()
        # The conditional UPDATE in mark_cancelled preserves the 'executed' row
        # (status stays 'executed', cancel_reason stays NULL). The replay event
        # is recorded in the audit_log table instead.
        row = _sync_fetchone(
            "SELECT status, cancel_reason FROM reset_db_requests WHERE token_hash=%s",
            (th,),
        )
        assert row[0] == "executed"
        assert row[1] is None
        # Audit log carries the replay attempt with cancel_reason="status_invalid"
        audit = latest_audit()
        assert audit["action"] == "reset_db_blocked"
        detail = json.loads(audit["detail_json"])
        assert detail["cancel_reason"] == "status_invalid"
    finally:
        for rn in regnos:
            cleanup_equipment(rn)


# ── 18: routes are registered (rate-limit decorator presence) ─────────────────

def test_routes_registered():
    from web.main import app
    paths = {r.path for r in app.routes}
    assert "/api/users/admin/reset-database/request" in paths
    assert "/api/users/admin/reset-database/execute" in paths
    # Old endpoint must be gone
    assert "/api/users/admin/reset-database" not in paths


# ── B3.2: reset purges equipment audit rows ───────────────────────────────────

async def test_reset_purges_equipment_audit_only(admin_client: AsyncClient, monkeypatch):
    """หลัง reset → audit ที่ entity='equipment' ถูกล้าง แต่ login/logout/reset_db audit ต้องคงอยู่
    (round 11 M3 — sequence restart ทำให้ id ใหม่ inherit history เก่า)"""
    monkeypatch.setattr(settings, "reset_db_cooldown_seconds", 0)
    regno = "PYTEST-RESETAUDIT-001"
    _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (regno,))
    try:
        # ตอน create เกิด audit entity='equipment'
        eq_create = await admin_client.post("/api/equipment", json={
            "registration_no": regno, "name": "ครุภัณฑ์สำหรับ reset audit test",
            "quantity": 1,
        })
        assert eq_create.status_code == 201
        before_eq_count = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE entity = 'equipment'"
        )[0]
        assert before_eq_count >= 1

        before_login_count = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE action IN ('login', 'login_fail')"
        )[0]

        # ทำ reset
        req = await admin_client.post("/api/users/admin/reset-database/request",
                                      json={"current_password": TEST_ADMIN_PASS,
                                            "reason": "test reset purges equipment audit"})
        assert req.status_code == 201
        p = req.json()
        exe = await admin_client.post("/api/users/admin/reset-database/execute",
                                      json={"token": p["token"], "confirm_phrase": REQUIRED_PHRASE,
                                            "expected_count": p["expected_count"]})
        assert exe.status_code == 200

        # equipment audit ต้องถูกล้าง
        after_eq = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE entity = 'equipment'"
        )[0]
        assert after_eq == 0, f"expected 0 equipment audit rows after reset, got {after_eq}"

        # login/logout audit ยังอยู่ (ทำก่อน reset)
        after_login = _sync_fetchone(
            "SELECT COUNT(*) FROM audit_log WHERE action IN ('login', 'login_fail')"
        )[0]
        assert after_login >= before_login_count, \
            "login/logout audit ต้องไม่หาย"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (regno,))
