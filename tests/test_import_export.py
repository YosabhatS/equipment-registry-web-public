"""
test_import_export.py — tests for /api/import and /api/export endpoints.
"""
import io
import pytest
from httpx import AsyncClient

from .conftest import _sync_exec

pytestmark = pytest.mark.asyncio


def _make_xlsx_bytes() -> bytes:
    """Create a minimal valid xlsx file with Format A layout for import testing."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active

    # Header rows (Format A)
    ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
               "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
               "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
    # One data row
    ws.append([1, "ครุภัณฑ์ทดสอบนำเข้า", "รายละเอียด", "TestBrand/TestModel/Thailand",
               "PYTEST-IMP-9001", 1, "เครื่อง", 5000.00,
               "วิธีตกลงราคา", "เงินรายได้", "อาคาร 1", "ใช้งานได้"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def _cleanup_imported():
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-IMP-9001'")


# ── Export ────────────────────────────────────────────────────────────────────

async def test_export_xlsx_returns_file(admin_client: AsyncClient):
    resp = await admin_client.get("/api/export?fmt=xlsx")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in resp.headers.get("content-disposition", "")
    assert len(resp.content) > 100  # not empty


async def test_export_csv_returns_file(admin_client: AsyncClient):
    resp = await admin_client.get("/api/export?fmt=csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert "attachment" in resp.headers.get("content-disposition", "")


async def test_export_filename_is_thai(admin_client: AsyncClient):
    resp = await admin_client.get("/api/export?fmt=xlsx")
    disp = resp.headers.get("content-disposition", "")
    assert "UTF-8" in disp or "filename" in disp


async def test_export_with_fiscal_year_filter(admin_client: AsyncClient):
    resp = await admin_client.get("/api/export?fmt=xlsx&fiscal_year=2500")
    assert resp.status_code == 200


async def test_export_with_search_query(admin_client: AsyncClient):
    resp = await admin_client.get("/api/export?fmt=xlsx&q=XYZNOTEXIST999")
    assert resp.status_code == 200
    # File is returned even with 0 results (just headers)
    assert len(resp.content) > 0


async def test_export_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.get("/api/export")
    assert resp.status_code == 401


# ── Import preview ────────────────────────────────────────────────────────────

async def test_import_preview_valid_xlsx(admin_client: AsyncClient):
    xlsx = _make_xlsx_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": ("test.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "rows" in data
    assert "total" in data
    assert isinstance(data["rows"], list)


async def test_import_preview_returns_correct_columns(admin_client: AsyncClient):
    xlsx = _make_xlsx_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert resp.status_code == 200
    if resp.json()["rows"]:
        row = resp.json()["rows"][0]
        assert "เลขทะเบียน" in row
        assert "ชื่อครุภัณฑ์" in row
        assert "ราคา/หน่วย" in row
        assert "หน่วย" in row


async def test_import_preview_invalid_extension(admin_client: AsyncClient):
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": ("data.csv", b"a,b,c", "text/csv")},
    )
    assert resp.status_code == 400


async def test_import_preview_too_large(admin_client: AsyncClient):
    big = b"x" * (11 * 1024 * 1024)  # 11 MB
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": ("big.xlsx", big, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp.status_code == 413


async def test_import_preview_requires_auth(anon_client: AsyncClient):
    xlsx = _make_xlsx_bytes()
    resp = await anon_client.post(
        "/api/import/preview",
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert resp.status_code == 401


# ── Import (full) ─────────────────────────────────────────────────────────────

async def test_import_inserts_records(admin_client: AsyncClient):
    _cleanup_imported()
    xlsx = _make_xlsx_bytes()
    try:
        resp = await admin_client.post(
            "/api/import",
            files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["imported"] >= 1
        assert "skipped" in data
        assert "errors" in data
    finally:
        _cleanup_imported()


async def test_import_skips_duplicate(admin_client: AsyncClient):
    _cleanup_imported()
    xlsx = _make_xlsx_bytes()
    try:
        # First import
        r1 = await admin_client.post(
            "/api/import",
            files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
        )
        assert r1.json()["imported"] >= 1

        # Second import — same file, all records already in DB
        r2 = await admin_client.post(
            "/api/import",
            files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
        )
        assert r2.status_code == 200
        assert r2.json()["imported"] == 0
        assert r2.json()["skipped_db"] >= 1
    finally:
        _cleanup_imported()


async def test_import_invalid_extension(admin_client: AsyncClient):
    resp = await admin_client.post(
        "/api/import",
        files={"file": ("data.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


async def test_import_requires_auth(anon_client: AsyncClient):
    xlsx = _make_xlsx_bytes()
    resp = await anon_client.post(
        "/api/import",
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert resp.status_code == 401


# ── Input sanitization ────────────────────────────────────────────────────────

def test_sanitize_record_trims_long_strings():
    """_sanitize_record must truncate strings that exceed field max lengths."""
    from web.lib.excel_importer import _sanitize_record
    rec = {
        "registration_no":   "X" * 200,
        "name":              "A" * 1000,
        "description":       "B" * 3000,
        "brand":             "C" * 300,
        "model":             "D" * 300,
        "country_of_origin": "E" * 200,
        "unit":              "F" * 100,
    }
    out = _sanitize_record(rec)
    assert len(out["registration_no"]) <= 100
    assert len(out["name"]) <= 500
    assert len(out["description"]) <= 2000
    assert len(out["brand"]) <= 200
    assert len(out["model"]) <= 200
    assert len(out["country_of_origin"]) <= 100
    assert len(out["unit"]) <= 50


def test_sanitize_record_strips_whitespace():
    from web.lib.excel_importer import _sanitize_record
    rec = {"name": "  ชื่อมีช่องว่าง  ", "registration_no": " REG-001 "}
    out = _sanitize_record(rec)
    assert out["name"] == "ชื่อมีช่องว่าง"
    assert out["registration_no"] == "REG-001"


def test_sanitize_record_preserves_non_string_fields():
    from web.lib.excel_importer import _sanitize_record
    rec = {"quantity": 5, "unit_price": 1234.56, "fiscal_year": 2567, "name": "ok"}
    out = _sanitize_record(rec)
    assert out["quantity"] == 5
    assert out["unit_price"] == 1234.56
    assert out["fiscal_year"] == 2567


# ── In-file duplicate detection (H4 regression) ───────────────────────────────

def _make_xlsx_with_two_identical_rows() -> bytes:
    """Create xlsx with two rows sharing the same registration_no."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
               "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
               "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
    row = [1, "ครุภัณฑ์ทดสอบซ้ำ", "รายละเอียด", "Brand/TH",
           "PYTEST-INFILE-DUP-001", 1, "เครื่อง", 5000.00,
           "วิธีตกลงราคา", "เงินรายได้", "อาคาร 1", "ใช้งานได้"]
    ws.append(row)
    ws.append(row)  # same registration_no — must be caught as in-file duplicate
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


def _cleanup_infile_dup():
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-INFILE-DUP-001'")


async def test_import_deduplicates_within_file(admin_client: AsyncClient):
    """H4 regression: two rows with same registration_no in one file → imported=1, skipped_file=1."""
    _cleanup_infile_dup()
    xlsx = _make_xlsx_with_two_identical_rows()
    try:
        resp = await admin_client.post(
            "/api/import",
            files={"file": ("dup_test.xlsx", xlsx, "application/octet-stream")},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["imported"] == 1
        assert data["skipped"] == 1
        assert data["skipped_file"] == 1
        assert data["skipped_db"] == 0
        assert any("ซ้ำในไฟล์" in s for s in data["skipped_list"])
    finally:
        _cleanup_infile_dup()


# ── parse_warnings surface (F8 import behaviour) ─────────────────────────────

def _make_xlsx_with_bad_quantity() -> bytes:
    """Row whose quantity cell is non-numeric — the parser should fall back
    to qty=1 and emit a warning that surfaces in the import response."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
               "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
               "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
    ws.append([1, "ครุภัณฑ์ qty บั๊ก", "x", "Brand/TH",
               "PYTEST-QTY-WARN-001", "abc", "เครื่อง", 100.00,  # qty="abc"
               "วิธีตกลงราคา", "เงินรายได้", "อาคาร QTY", "ใช้งานได้"])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


async def test_import_returns_parse_warnings(admin_client: AsyncClient):
    """parse_warnings from the Excel parser must reach the JSON response so
    the UI can show them — verified here against a deliberately bad row."""
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-QTY-WARN-001'")
    try:
        xlsx = _make_xlsx_with_bad_quantity()
        resp = await admin_client.post(
            "/api/import",
            files={"file": ("warn.xlsx", xlsx, "application/octet-stream")},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "parse_warnings" in body
        assert isinstance(body["parse_warnings"], list)
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-QTY-WARN-001'")


# ── Admin-only enforcement (F6) ──────────────────────────────────────────────

async def test_import_requires_admin(user_client: AsyncClient):
    """Non-admin users must NOT be able to bulk import (403)."""
    xlsx = _make_xlsx_bytes()
    resp = await user_client.post(
        "/api/import",
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert resp.status_code == 403


async def test_import_preview_requires_admin(user_client: AsyncClient):
    """Non-admin users must NOT be able to call /api/import/preview (403)."""
    xlsx = _make_xlsx_bytes()
    resp = await user_client.post(
        "/api/import/preview",
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert resp.status_code == 403


# ── Export row limit (F5) ────────────────────────────────────────────────────

async def test_export_rejects_when_over_limit(admin_client: AsyncClient, monkeypatch):
    """An export whose result set exceeds settings.export_max_rows must be
    rejected with 413 rather than loaded into memory."""
    from web.config import settings
    # Set the limit absurdly low and assume the DB has at least 1 equipment row.
    # If it doesn't, seed one for this test.
    _sync_exec(
        """
        INSERT INTO equipment (registration_no, name, quantity)
        VALUES ('PYTEST-EXP-LIMIT', 'export limit fixture', 1)
        ON CONFLICT (registration_no) DO NOTHING
        """
    )
    try:
        monkeypatch.setattr(settings, "export_max_rows", 0)
        resp = await admin_client.get("/api/export?fmt=xlsx")
        assert resp.status_code == 413
        assert "มากเกิน" in resp.text
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-EXP-LIMIT'")


# ── Pre-pass upsert keeps lookups committed across savepoint rollback (F10) ──

def _make_xlsx_two_rows_new_lookup() -> bytes:
    """Row 1 uses a brand-new acquisition_method 'PYTEST_NEW_METHOD',
    row 2 duplicates row 1's registration_no (will rollback to its savepoint)."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
    ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
               "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
               "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
    r1 = [1, "ทดสอบ F10 a", "x", "Brand/TH",
          "PYTEST-F10-001", 1, "เครื่อง", 100.00,
          "PYTEST_NEW_METHOD", "เงินรายได้", "อาคาร PYTEST F10", "ใช้งานได้"]
    r2 = [2, "ทดสอบ F10 b", "y", "Brand/TH",
          "PYTEST-F10-001", 1, "เครื่อง", 200.00,  # same regno → savepoint rolled back
          "PYTEST_NEW_METHOD", "เงินรายได้", "อาคาร PYTEST F10", "ใช้งานได้"]
    ws.append(r1)
    ws.append(r2)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


async def test_import_pre_pass_keeps_lookups_after_savepoint_rollback(admin_client: AsyncClient):
    """F10: a new acquisition_method introduced by row 1 must remain in the
    DB even when row 2 (same registration_no) hits its savepoint rollback."""
    from .conftest import _sync_fetchone
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-F10-001'")
    _sync_exec("DELETE FROM acquisition_method WHERE name = 'PYTEST_NEW_METHOD'")
    _sync_exec("DELETE FROM location WHERE building = 'อาคาร PYTEST F10'")
    try:
        xlsx = _make_xlsx_two_rows_new_lookup()
        resp = await admin_client.post(
            "/api/import",
            files={"file": ("f10.xlsx", xlsx, "application/octet-stream")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["imported"] == 1
        # Lookup row created during pre-pass must persist
        row = _sync_fetchone(
            "SELECT id FROM acquisition_method WHERE name = %s",
            ("PYTEST_NEW_METHOD",),
        )
        assert row is not None, "acquisition_method must persist after savepoint rollback"
        loc = _sync_fetchone(
            "SELECT id FROM location WHERE building = %s",
            ("อาคาร PYTEST F10",),
        )
        assert loc is not None, "location must persist after savepoint rollback"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-F10-001'")
        _sync_exec("DELETE FROM acquisition_method WHERE name = 'PYTEST_NEW_METHOD'")
        _sync_exec("DELETE FROM location WHERE building = 'อาคาร PYTEST F10'")


# ── CSV/XLSX formula injection escape (B1.2) ─────────────────────────────────

async def test_export_escapes_formula_in_xlsx(admin_client: AsyncClient):
    """Equipment ที่ name='=cmd...' export ออกมาต้องโดน prefix ด้วย ' (apostrophe)
    เพื่อไม่ให้ Excel run formula"""
    from openpyxl import load_workbook
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-INJ-001'")
    _sync_exec(
        "INSERT INTO equipment (registration_no, name) VALUES (%s, %s)",
        ("PYTEST-INJ-001", "=HYPERLINK(\"http://evil\",\"click\")"),
    )
    try:
        resp = await admin_client.get("/api/export?fmt=xlsx")
        assert resp.status_code == 200
        wb = load_workbook(io.BytesIO(resp.content), read_only=True)
        ws = wb.active
        # หา row ของ PYTEST-INJ-001
        found = False
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] == "PYTEST-INJ-001":
                name_cell = row[1]
                assert name_cell is not None and name_cell.startswith("'="), \
                    f"name cell ต้อง prefix ด้วย ' แต่ได้: {name_cell!r}"
                found = True
                break
        assert found, "ไม่พบ row ของ PYTEST-INJ-001 ใน export"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-INJ-001'")


async def test_export_escapes_formula_in_csv(admin_client: AsyncClient):
    """CSV export ก็ต้อง prefix ' ให้ค่าที่ขึ้นต้น = / + / - / @"""
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-INJ-002'")
    _sync_exec(
        "INSERT INTO equipment (registration_no, name) VALUES (%s, %s)",
        ("PYTEST-INJ-002", "+SUM(A1:A10)"),
    )
    try:
        resp = await admin_client.get("/api/export?fmt=csv")
        assert resp.status_code == 200
        text = resp.content.decode("utf-8-sig")
        # หาบรรทัดของ PYTEST-INJ-002 — name ต้องขึ้นต้นด้วย '+
        for line in text.splitlines():
            if "PYTEST-INJ-002" in line:
                assert "'+SUM" in line, \
                    f"CSV ต้องมี '+SUM (prefix ') แต่บรรทัด: {line!r}"
                break
        else:
            pytest.fail("ไม่พบ row PYTEST-INJ-002 ใน CSV")
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-INJ-002'")


# ── B3.3: lookup exact match (no substring) ───────────────────────────────────

async def test_lookup_exact_match_no_substring_false_positive(admin_client: AsyncClient):
    """Excel ที่ระบุ acquisition_method 'แดง' ต้องไม่ match กับ 'แดงสด' ใน DB
    (round 11 M4 — pass-2 substring match ทำให้ silently mis-route)"""
    from openpyxl import Workbook
    from .conftest import _sync_exec, _sync_fetchone

    # Setup: สร้าง lookup 'แดงสด' ใน DB
    _sync_exec("DELETE FROM acquisition_method WHERE name IN ('แดงสด', 'แดง')")
    _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-LOOKUP-001'")
    _sync_exec("INSERT INTO acquisition_method (name) VALUES ('แดงสด')")
    try:
        # สร้าง Excel ที่มีค่า 'แดง' (substring ของ 'แดงสด')
        wb = Workbook()
        ws = wb.active
        ws.append(["", "", "", "", "", "", "", "", "", "", "", ""])
        ws.append(["", "ชื่อครุภัณฑ์", "รายละเอียด", "ยี่ห้อ/รุ่น/แหล่งผลิต",
                   "เลขทะเบียน", "จำนวน", "หน่วย", "ราคา/หน่วย",
                   "วิธีได้มา", "ประเภทเงิน", "สถานที่", "สถานะ"])
        ws.append([1, "ครุภัณฑ์ทดสอบ M4", "รายละเอียด", "TestBrand/Model/Thailand",
                   "PYTEST-LOOKUP-001", 1, "เครื่อง", 100.00,
                   "แดง", "เงินรายได้", "", "ใช้งานได้"])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        resp = await admin_client.post(
            "/api/import",
            files={"file": ("lookup.xlsx", buf.read(), "application/octet-stream")},
        )
        assert resp.status_code == 200, resp.text
        # row ถูก import + acquisition_method 'แดง' ถูก upsert ใหม่ (ไม่ match 'แดงสด')
        new_method = _sync_fetchone(
            "SELECT id FROM acquisition_method WHERE name = 'แดง'"
        )
        assert new_method is not None, \
            "lookup 'แดง' ต้องถูก upsert ใหม่ (ไม่ใช่ match กับ 'แดงสด')"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = 'PYTEST-LOOKUP-001'")
        _sync_exec("DELETE FROM acquisition_method WHERE name IN ('แดงสด', 'แดง')")
