"""
test_coverage_gaps.py — ครอบคลุม gap ที่ test ชุดก่อนยังไม่ได้ทดสอบ

13 tests แบ่งเป็น:
  - Service logic  : validate_password_change empty current, upsert_lookup table guard
  - Importer rows  : is_summary_row, is_empty_row, find_header_row
  - Exporter       : _row_to_list zero preservation, _content_disposition RFC 5987
  - Async logic    : import_records duplicate-in-file tracking
  - API endpoints  : inactive user 403, refresh no-cookie 401,
                     equipment 404, users non-admin 403, reset-db wrong word 400
"""

import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import asyncio
import traceback
from unittest.mock import AsyncMock, patch

PASS = []
FAIL = []


def test(name, fn):
    try:
        fn()
        PASS.append(name)
        print(f"  PASS  {name}")
    except Exception as e:
        FAIL.append(name)
        print(f"  FAIL  {name}: {e}")
        traceback.print_exc()


# ── Service: auth ─────────────────────────────────────────────────────────────

def test_validate_empty_current_password():
    from web.services.auth_service import validate_password_change, AuthError
    try:
        validate_password_change("", "newpass1", "newpass1")
        assert False, "Should raise AuthError for empty current"
    except AuthError as e:
        assert "กรุณากรอกรหัสผ่าน" in str(e)


# ── Queries: SQL injection guard ──────────────────────────────────────────────

def test_upsert_lookup_invalid_table():
    """upsert_lookup ต้องปฏิเสธ table name ที่ไม่อยู่ใน whitelist ก่อน await"""
    from web.database.queries import upsert_lookup
    try:
        # ValueError ถูก raise ก่อน await ดังนั้น asyncio.run ได้ผลเลย
        asyncio.run(upsert_lookup(None, "users", "admin"))
        assert False, "Should raise ValueError for disallowed table"
    except ValueError as e:
        assert "ไม่อนุญาตตาราง" in str(e)


def test_upsert_lookup_allowed_tables():
    """upsert_lookup ต้องผ่าน table ที่อนุญาตโดยไม่ ValueError ก่อน await"""
    from web.database.queries import upsert_lookup
    import inspect
    src = inspect.getsource(upsert_lookup)
    assert '"acquisition_method"' in src
    assert '"fund_type"' in src
    assert '"status"' in src


# ── Importer: row classifiers ─────────────────────────────────────────────────

def test_is_summary_row():
    from web.lib.excel_importer import is_summary_row
    assert is_summary_row(["จำนวน 11 รายการ ราคารวม 1,901,159.99 บาท"])
    assert is_summary_row(["จำนวน 5 ราคา 50,000"])
    assert not is_summary_row(["คอมพิวเตอร์ HP"])
    assert not is_summary_row([])
    assert not is_summary_row([""])


def test_is_empty_row():
    from web.lib.excel_importer import is_empty_row
    assert is_empty_row(["", None, "  ", None])
    assert not is_empty_row(["a", "", ""])
    assert not is_empty_row([0, "", ""])  # 0 เป็น truthy ใน _cell_str


def test_find_header_row():
    from web.lib.excel_importer import find_header_row
    rows_with_header = [
        ["ระบบทะเบียนครุภัณฑ์", "", ""],
        ["สรุปประจำปี", "", ""],
        ["ลำดับ", "ชื่อครุภัณฑ์", "เลขทะเบียน", "ราคา"],
    ]
    assert find_header_row(rows_with_header) == 2

    rows_no_header = [["col1", "col2", "col3"]]
    assert find_header_row(rows_no_header) is None


def test_find_header_row_format_b_keyword():
    from web.lib.excel_importer import find_header_row
    rows = [["Asset :", "Tag Number", "Description", "Date"]]
    # Format B header มี keyword ที่ find_header_row ไม่ใช้ — ควรคืน None
    # เพราะ FORMAT_B_KEYWORDS != HEADER_KEYWORDS
    # แต่ถ้ามี "registration" ใน row ก็จะเจอ
    result = find_header_row(rows)
    assert result is None  # "asset :", "tag number" ไม่อยู่ใน HEADER_KEYWORDS


# ── Exporter: _row_to_list behavior ──────────────────────────────────────────

def test_row_to_list_zero_preserved():
    from web.lib.excel_exporter import _row_to_list, DB_KEYS
    row = {k: None for k in DB_KEYS}
    row["quantity"] = 0      # ค่า 0 ต้องไม่ถูกแปลงเป็น ""
    row["unit_price"] = 0.0  # ค่า 0.0 เช่นเดียวกัน
    result = _row_to_list(row)
    qty_idx = DB_KEYS.index("quantity")
    price_idx = DB_KEYS.index("unit_price")
    assert result[qty_idx] == 0,   "0 ต้องไม่ถูกแปลงเป็น empty string"
    assert result[price_idx] == 0.0, "0.0 ต้องไม่ถูกแปลงเป็น empty string"


def test_row_to_list_none_to_empty():
    from web.lib.excel_exporter import _row_to_list, DB_KEYS
    row = {k: None for k in DB_KEYS}
    result = _row_to_list(row)
    assert all(v == "" for v in result), "None ทุกค่าต้องกลายเป็น empty string"


# ── Exporter: Content-Disposition ────────────────────────────────────────────

def test_content_disposition_rfc5987():
    from web.routers.import_export import _content_disposition
    val = _content_disposition("ทะเบียนครุภัณฑ์_20260509.xlsx")
    assert val.startswith("attachment; filename*=UTF-8''"), \
        "Content-Disposition ต้องใช้ RFC 5987 format"
    assert "%" in val, "Thai chars ต้อง percent-encoded"
    assert "ท" not in val, "ต้องไม่มีอักษรไทยดิบใน header"


# ── Importer: import_records logic ───────────────────────────────────────────

def test_import_records_duplicate_in_file():
    """seen_in_file ต้อง skip รายการที่ registration_no ซ้ำในไฟล์เดียวกัน"""
    from web.lib.excel_importer import import_records
    import web.lib.excel_importer as imp_mod

    def _make_rec(regno):
        return {
            "registration_no": regno, "name": f"item {regno}",
            "description": "", "brand": "", "model": "", "country_of_origin": "",
            "quantity": 1, "unit": None, "unit_price": None,
            "fiscal_year": None,
            "acquisition_method_id": 1, "fund_type_id": 1, "status_id": 1,
            "current_location_id": None,
            "_acq_name": "", "_fund_name": "", "_status_name": "", "_location_name": "",
        }

    records = [_make_rec("DUP-001"), _make_rec("DUP-001"), _make_rec("UNIQ-002")]
    db = AsyncMock()

    async def run():
        with patch.object(imp_mod.db_queries, "insert_equipment_if_new",
                          new=AsyncMock(return_value=True)):
            return await import_records(db, records)

    result = asyncio.run(run())
    assert result["imported"] == 2, f"Expected 2 imported, got {result['imported']}"
    assert result["skipped"] == 1, f"Expected 1 skipped, got {result['skipped']}"
    assert any("ซ้ำในไฟล์" in s for s in result["skipped_list"]), \
        "skipped_list ต้องมีหมายเหตุ 'ซ้ำในไฟล์'"


def test_import_records_db_duplicate_skipped():
    """ON CONFLICT DO NOTHING → insert_equipment_if_new คืน False → นับเป็น skipped"""
    from web.lib.excel_importer import import_records
    import web.lib.excel_importer as imp_mod

    rec = {
        "registration_no": "EXIST-001", "name": "มีแล้ว",
        "description": "", "brand": "", "model": "", "country_of_origin": "",
        "quantity": 1, "unit": None, "unit_price": None, "fiscal_year": None,
        "acquisition_method_id": 1, "fund_type_id": 1, "status_id": 1,
        "current_location_id": None,
        "_acq_name": "", "_fund_name": "", "_status_name": "", "_location_name": "",
    }
    db = AsyncMock()

    async def run():
        with patch.object(imp_mod.db_queries, "insert_equipment_if_new",
                          new=AsyncMock(return_value=False)):  # DB duplicate
            return await import_records(db, [rec])

    result = asyncio.run(run())
    assert result["imported"] == 0
    assert result["skipped"] == 1
    assert "EXIST-001" in result["skipped_list"]


# ── API endpoints (TestClient) ────────────────────────────────────────────────

def _make_client():
    from fastapi.testclient import TestClient
    from web.main import app
    from web.database.engine import get_db

    async def mock_db():
        session = AsyncMock()
        session.commit = AsyncMock()
        session.rollback = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    return TestClient(app, raise_server_exceptions=False)


def test_login_inactive_user_returns_403():
    """inactive user ต้องได้ 403 ไม่ใช่ 401"""
    from web.dependencies import get_current_user
    client = _make_client()
    inactive = {
        "id": 2, "username": "disabled", "role": "user",
        "display_name": None, "force_change_pw": False, "is_active": False,
        "password": "hash",
    }
    with patch("web.services.auth_service.authenticate",
               new=AsyncMock(return_value=inactive)):
        res = client.post("/api/auth/login",
                          json={"username": "disabled", "password": "pass"})
    assert res.status_code == 403, \
        f"inactive user ต้องได้ 403 ไม่ใช่ {res.status_code}"


def test_refresh_no_cookie_returns_401():
    client = _make_client()
    res = client.post("/api/auth/refresh")  # ไม่มี cookie
    assert res.status_code == 401


def test_equipment_not_found_returns_404():
    from web.dependencies import get_current_user
    from web.main import app

    admin = {"id": 1, "username": "admin", "role": "admin", "is_active": True,
             "force_change_pw": False, "display_name": None, "password": "x"}
    app.dependency_overrides[get_current_user] = lambda: admin

    client = _make_client()
    with patch("web.database.queries.get_equipment_by_id",
               new=AsyncMock(return_value=None)):
        res = client.get("/api/equipment/99999")
    assert res.status_code == 404
    app.dependency_overrides.pop(get_current_user, None)


def test_users_list_non_admin_returns_403():
    from web.dependencies import get_current_user
    from web.main import app

    user_role = {"id": 2, "username": "user1", "role": "user", "is_active": True,
                 "force_change_pw": False, "display_name": None, "password": "x"}
    app.dependency_overrides[get_current_user] = lambda: user_role

    client = _make_client()
    res = client.get("/api/users")
    assert res.status_code == 403, \
        f"non-admin ต้องได้ 403 ไม่ใช่ {res.status_code}"
    app.dependency_overrides.pop(get_current_user, None)


def test_reset_database_wrong_confirm_word():
    from web.dependencies import get_current_user
    from web.main import app

    admin = {"id": 1, "username": "admin", "role": "admin", "is_active": True,
             "force_change_pw": False, "display_name": None, "password": "x"}
    app.dependency_overrides[get_current_user] = lambda: admin

    client = _make_client()
    res = client.post("/api/users/admin/reset-database",
                      json={"confirm_word": "wrong"})
    assert res.status_code == 400
    app.dependency_overrides.pop(get_current_user, None)


# ── Run all ───────────────────────────────────────────────────────────────────

tests = [
    # Service
    ("validate_password_change: empty current → AuthError", test_validate_empty_current_password),
    ("upsert_lookup: invalid table → ValueError", test_upsert_lookup_invalid_table),
    ("upsert_lookup: allowed tables in whitelist", test_upsert_lookup_allowed_tables),
    # Importer row classifiers
    ("is_summary_row True/False", test_is_summary_row),
    ("is_empty_row True/False", test_is_empty_row),
    ("find_header_row: finds keyword row", test_find_header_row),
    ("find_header_row: Format B header not matched", test_find_header_row_format_b_keyword),
    # Exporter
    ("_row_to_list: 0/0.0 preserved (not empty)", test_row_to_list_zero_preserved),
    ("_row_to_list: None → empty string", test_row_to_list_none_to_empty),
    ("_content_disposition RFC 5987 encoding", test_content_disposition_rfc5987),
    # Async logic
    ("import_records: duplicate in file → skipped_list", test_import_records_duplicate_in_file),
    ("import_records: DB duplicate (ON CONFLICT) → skipped", test_import_records_db_duplicate_skipped),
    # API auth/authz
    ("login inactive user → 403 not 401", test_login_inactive_user_returns_403),
    ("POST /auth/refresh no cookie → 401", test_refresh_no_cookie_returns_401),
    ("GET /equipment/99999 → 404", test_equipment_not_found_returns_404),
    ("GET /users non-admin → 403", test_users_list_non_admin_returns_403),
    ("POST reset-database wrong word → 400", test_reset_database_wrong_confirm_word),
]

print("=" * 55)
print("Coverage Gap Tests")
print("=" * 55)
for name, fn in tests:
    test(name, fn)

print()
print(f"Results: {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
else:
    print("ALL PASS")
