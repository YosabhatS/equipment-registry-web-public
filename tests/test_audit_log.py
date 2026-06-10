"""
test_audit_log.py — verify that every security-sensitive endpoint actually
writes a row to the audit_log table. The router code wraps every write_audit_log
call in try/except, so a silent failure (e.g. schema drift) would not surface
in any other test.
"""
import io
import json

import pytest
from httpx import AsyncClient
from openpyxl import Workbook

from .conftest import (
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    audit_count, latest_audit,
    _sync_exec, _sync_fetchone, _upsert_user,
    cleanup_user, cleanup_equipment,
)

pytestmark = pytest.mark.asyncio


# ── Login flow ────────────────────────────────────────────────────────────────

async def test_login_success_writes_audit(anon_client: AsyncClient):
    before = audit_count()
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.status_code == 200
    assert audit_count() == before + 1
    row = latest_audit()
    assert row["action"] == "login"
    admin_id = _sync_fetchone("SELECT id FROM users WHERE username = %s",
                              (TEST_ADMIN_USER,))[0]
    assert row["user_id"] == admin_id


async def test_login_fail_wrong_password_writes_audit(anon_client: AsyncClient):
    before = audit_count()
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": "WRONG_999"})
    assert resp.status_code == 401
    assert audit_count() == before + 1
    row = latest_audit()
    assert row["action"] == "login_fail"
    assert row["user_id"] is None  # unknown-user attempt is anonymous
    detail = json.loads(row["detail_json"]) if row["detail_json"] else {}
    assert detail.get("username") == TEST_ADMIN_USER


async def test_login_fail_inactive_writes_audit(
    anon_client: AsyncClient, admin_client: AsyncClient,
):
    cleanup_user("pytest_audit_inactive")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_audit_inactive",
        "password": "AuditInact1!",
        "role": "user",
    })
    uid = create.json()["id"]
    try:
        await admin_client.put(f"/api/users/{uid}", json={"is_active": False})
        before = audit_count()
        resp = await anon_client.post("/api/auth/login",
                                      json={"username": "pytest_audit_inactive",
                                            "password": "AuditInact1!"})
        assert resp.status_code == 403
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "login_fail"
        assert row["user_id"] == uid  # known but inactive — tagged with user_id
        detail = json.loads(row["detail_json"]) if row["detail_json"] else {}
        assert detail.get("reason") == "inactive"
    finally:
        await admin_client.delete(f"/api/users/{uid}")


# ── Equipment CRUD ────────────────────────────────────────────────────────────

_AUDIT_EQ_REGNO = "PYTEST-AUDIT-EQ-001"


def _eq_payload(regno: str = _AUDIT_EQ_REGNO, **overrides) -> dict:
    base = {
        "registration_no": regno,
        "name":            "audit-test equipment",
        "description":     "",
        "brand":           "",
        "model":           "",
        "country_of_origin": "",
        "quantity":        1,
        "unit":            "เครื่อง",
        "unit_price":      0,
        "fiscal_year":     2567,
        "acquisition_method_id": None,
        "fund_type_id":          None,
        "status_id":             None,
        "current_location_id":   None,
    }
    base.update(overrides)
    return base


async def test_create_equipment_writes_audit(admin_client: AsyncClient):
    cleanup_equipment(_AUDIT_EQ_REGNO)
    try:
        before = audit_count()
        resp = await admin_client.post("/api/equipment", json=_eq_payload())
        assert resp.status_code == 201
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "create"
        assert row["entity"] == "equipment"
        detail = json.loads(row["detail_json"])
        assert detail["registration_no"] == _AUDIT_EQ_REGNO
    finally:
        cleanup_equipment(_AUDIT_EQ_REGNO)


async def test_update_equipment_writes_audit(admin_client: AsyncClient):
    cleanup_equipment(_AUDIT_EQ_REGNO)
    try:
        await admin_client.post("/api/equipment", json=_eq_payload())
        eq_id = _sync_fetchone("SELECT id FROM equipment WHERE registration_no=%s",
                               (_AUDIT_EQ_REGNO,))[0]
        before = audit_count()
        resp = await admin_client.put(f"/api/equipment/{eq_id}",
                                      json=_eq_payload(name="audit renamed"))
        assert resp.status_code == 200
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "update"
        assert row["entity"] == "equipment"
        assert row["entity_id"] == eq_id
    finally:
        cleanup_equipment(_AUDIT_EQ_REGNO)


async def test_delete_equipment_writes_audit(admin_client: AsyncClient):
    cleanup_equipment(_AUDIT_EQ_REGNO)
    try:
        await admin_client.post("/api/equipment", json=_eq_payload())
        eq_id = _sync_fetchone("SELECT id FROM equipment WHERE registration_no=%s",
                               (_AUDIT_EQ_REGNO,))[0]
        before = audit_count()
        resp = await admin_client.delete(f"/api/equipment/{eq_id}")
        assert resp.status_code == 200
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "delete"
        assert row["entity"] == "equipment"
        assert row["entity_id"] == eq_id
        detail = json.loads(row["detail_json"])
        assert detail["registration_no"] == _AUDIT_EQ_REGNO
    finally:
        cleanup_equipment(_AUDIT_EQ_REGNO)


# ── User management ──────────────────────────────────────────────────────────

async def test_create_user_writes_audit(admin_client: AsyncClient):
    cleanup_user("pytest_audit_newuser")
    try:
        before = audit_count()
        resp = await admin_client.post("/api/users", json={
            "username": "pytest_audit_newuser",
            "password": "AuditNew1!",
            "role": "user",
        })
        assert resp.status_code == 201
        uid = resp.json()["id"]
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "create"
        assert row["entity"] == "user"
        assert row["entity_id"] == uid
        detail = json.loads(row["detail_json"])
        assert detail["username"] == "pytest_audit_newuser"
        assert detail["role"] == "user"
    finally:
        cleanup_user("pytest_audit_newuser")


async def test_reset_password_writes_audit(admin_client: AsyncClient):
    cleanup_user("pytest_audit_resetpw")
    try:
        create = await admin_client.post("/api/users", json={
            "username": "pytest_audit_resetpw",
            "password": "ResetPw1!",
            "role": "user",
        })
        uid = create.json()["id"]
        before = audit_count()
        resp = await admin_client.post(f"/api/users/{uid}/reset-password",
                                       json={"current_password": TEST_ADMIN_PASS,
                                             "new_password": "ResetPw2@"})
        assert resp.status_code == 200
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "reset_password"
        assert row["entity"] == "user"
        assert row["entity_id"] == uid
    finally:
        cleanup_user("pytest_audit_resetpw")


async def test_delete_user_writes_audit(admin_client: AsyncClient):
    cleanup_user("pytest_audit_deluser")
    try:
        create = await admin_client.post("/api/users", json={
            "username": "pytest_audit_deluser",
            "password": "DelUser1!",
            "role": "user",
        })
        uid = create.json()["id"]
        before = audit_count()
        resp = await admin_client.delete(f"/api/users/{uid}")
        assert resp.status_code == 200
        assert audit_count() == before + 1
        row = latest_audit()
        # The router uses action="deactivate" because delete is soft (is_active=False)
        assert row["action"] == "deactivate"
        assert row["entity"] == "user"
        assert row["entity_id"] == uid
    finally:
        cleanup_user("pytest_audit_deluser")


# ── Import ───────────────────────────────────────────────────────────────────

def _make_import_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
               "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
               "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
    ws.append([1, "audit import row", "x", "Brand/TH",
               "PYTEST-AUDIT-IMP-001", 1, "เครื่อง", 100.00,
               "วิธีตกลงราคา", "เงินรายได้", "อาคาร AUDIT", "ใช้งานได้"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


async def test_import_writes_audit(admin_client: AsyncClient):
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-AUDIT-IMP-001'")
    try:
        xlsx = _make_import_xlsx()
        before = audit_count()
        resp = await admin_client.post(
            "/api/import",
            files={"file": ("audit.xlsx", xlsx, "application/octet-stream")},
        )
        assert resp.status_code == 200
        assert audit_count() == before + 1
        row = latest_audit()
        assert row["action"] == "import"
        detail = json.loads(row["detail_json"])
        assert detail["filename"] == "audit.xlsx"
        assert detail["imported"] >= 1
        assert "skipped" in detail
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-AUDIT-IMP-001'")
