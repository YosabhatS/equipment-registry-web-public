"""ทดสอบ Phase 2 — Import/Export Excel โดยไม่ต้องต่อ database จริง"""
import sys
import os
import io
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import traceback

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


# ── Importer: pure parse helpers ──────────────────────────────────────────────

def test_cell_str():
    from web.lib.excel_importer import _cell_str
    assert _cell_str(None) == ""
    assert _cell_str(1.0) == "1.0"
    assert _cell_str("  hello  ") == "hello"
    assert _cell_str(0) == "0"


def test_parse_brand_model_country():
    from web.lib.excel_importer import parse_brand_model_country
    b, m, c = parse_brand_model_country("IBM / 306m / USA")
    assert b == "IBM" and m == "306m" and c == "USA"
    b2, m2, c2 = parse_brand_model_country(" /  / ")
    assert b2 == "" and m2 == "" and c2 == ""
    b3, m3, _ = parse_brand_model_country("DELL")
    assert b3 == "DELL" and m3 == ""


def test_parse_quantity():
    from web.lib.excel_importer import parse_quantity
    assert parse_quantity("3") == 3
    assert parse_quantity(2.0) == 2
    assert parse_quantity("") == 1
    assert parse_quantity(None) == 1
    assert parse_quantity("abc") == 1


def test_parse_price():
    from web.lib.excel_importer import parse_price
    assert parse_price("9,937.50") == 9937.50
    assert parse_price(15000.0) == 15000.0
    assert parse_price("") is None
    assert parse_price(None) is None


def test_lookup_id():
    from web.lib.excel_importer import _lookup_id
    items = [{"id": 1, "name": "ซื้อ"}, {"id": 2, "name": "บริจาค"}]
    assert _lookup_id("ซื้อ", items) == 1
    assert _lookup_id("บริจาค", items) == 2
    assert _lookup_id("", items) is None
    assert _lookup_id("ไม่มี", items) is None
    # partial match
    assert _lookup_id("ซื้อ", [{"id": 5, "name": "งบซื้อทรัพย์สิน"}]) == 5


def test_detect_format():
    from web.lib.excel_importer import detect_format
    rows_b = [["Asset :", "Tag Number", "Description"]]
    assert detect_format(rows_b) == "B"
    rows_a = [["ลำดับ", "ชื่อครุภัณฑ์", "เลขทะเบียน"]]
    assert detect_format(rows_a) == "A"


def test_is_year_header():
    from web.lib.excel_importer import is_year_header
    assert is_year_header(["*** ปีงบประมาณ 2549 ***"])
    assert not is_year_header(["คอมพิวเตอร์"])
    assert not is_year_header([])


def test_extract_fiscal_year():
    from web.lib.excel_importer import extract_fiscal_year
    assert extract_fiscal_year(["ปีงบประมาณ 2566"]) == 2566
    assert extract_fiscal_year(["*** งบประมาณ 2549 ***"]) == 2549
    assert extract_fiscal_year(["no year here"]) is None


def test_is_data_row():
    from web.lib.excel_importer import is_data_row
    row = [1, "คอมพิวเตอร์", "HP", "HP/Elite/TH", "A-001", 2, "เครื่อง"]
    assert is_data_row(row)
    assert not is_data_row(["", "", "", "", "", ""])
    assert not is_data_row(["not_num", "name", "desc", "bmc", "A-002", 1])


def test_fiscal_year_from_date():
    from web.lib.excel_importer import _fiscal_year_from_date
    from datetime import datetime
    # Oct → new fiscal year
    assert _fiscal_year_from_date(datetime(2015, 10, 1)) == 2559
    # Jan → same fiscal year
    assert _fiscal_year_from_date(datetime(2016, 1, 1)) == 2559
    # Sep = end of fiscal year
    assert _fiscal_year_from_date(datetime(2016, 9, 30)) == 2559
    # invalid
    assert _fiscal_year_from_date(None) is None


def test_get_preview_rows():
    from web.lib.excel_importer import get_preview_rows
    records = [
        {
            "registration_no": "A-001", "name": "คอม", "brand": "HP", "model": "Elite",
            "quantity": 1, "unit_price": 15000.0, "fiscal_year": 2566,
            "_acq_name": "ซื้อ", "_fund_name": "งบประมาณ", "_status_name": "ใช้งานได้",
            "_location_name": "อาคาร 1", "current_location_id": None,
        }
    ]
    rows = get_preview_rows(records)
    assert len(rows) == 1
    assert rows[0]["เลขทะเบียน"] == "A-001"
    assert rows[0]["วิธีได้มา"] == "ซื้อ"
    assert rows[0]["สถานที่"] == "อาคาร 1"


def test_get_preview_rows_max():
    from web.lib.excel_importer import get_preview_rows
    records = [{"registration_no": str(i), "name": f"item{i}", "brand": "",
                "model": "", "quantity": 1, "unit_price": None, "fiscal_year": None,
                "_acq_name": "", "_fund_name": "", "_status_name": "", "_location_name": "",
                "current_location_id": None} for i in range(20)]
    rows = get_preview_rows(records, max_rows=10)
    assert len(rows) == 10


# ── Exporter ──────────────────────────────────────────────────────────────────

def test_export_csv_to_bytes():
    from web.lib.excel_exporter import export_csv_to_bytes
    rows = [
        {"registration_no": "A-001", "name": "คอมพิวเตอร์", "description": None,
         "brand": "HP", "model": "Elite", "country_of_origin": None, "quantity": 1,
         "unit": None, "unit_price": 15000.0, "fiscal_year": 2566,
         "acquisition_method_name": "ซื้อ", "fund_type_name": "งบประมาณ",
         "status_name": "ใช้งานได้", "building": "อาคาร 1"}
    ]
    data = export_csv_to_bytes(rows)
    assert isinstance(data, bytes)
    # UTF-8 BOM
    assert data[:3] == b'\xef\xbb\xbf'
    decoded = data.decode("utf-8-sig")
    assert "เลขทะเบียน" in decoded
    assert "A-001" in decoded
    assert "คอมพิวเตอร์" in decoded


def test_export_xlsx_to_buffer():
    from web.lib.excel_exporter import export_xlsx_to_buffer
    rows = [
        {"registration_no": "B-001", "name": "เครื่องพิมพ์", "description": "",
         "brand": "Canon", "model": "LBP", "country_of_origin": "Japan", "quantity": 2,
         "unit": "เครื่อง", "unit_price": 8500.0, "fiscal_year": 2565,
         "acquisition_method_name": "บริจาค", "fund_type_name": "เงินรายได้",
         "status_name": "ใช้งานได้", "building": "อาคาร 2"}
    ]
    buf = export_xlsx_to_buffer(rows)
    assert hasattr(buf, 'read')
    # Verify xlsx magic bytes
    data = buf.read()
    assert data[:4] == b'PK\x03\x04', "Expected xlsx (zip) magic bytes"


def test_export_empty():
    from web.lib.excel_exporter import export_csv_to_bytes, export_xlsx_to_buffer
    csv_data = export_csv_to_bytes([])
    assert b'UTF-8' not in csv_data  # BOM is EF BB BF not string
    assert b'\xef\xbb\xbf' in csv_data  # has BOM
    buf = export_xlsx_to_buffer([])
    assert buf.read(4) == b'PK\x03\x04'


def test_csv_columns_order():
    from web.lib.excel_exporter import export_csv_to_bytes, THAI_HEADERS
    data = export_csv_to_bytes([])
    decoded = data.decode("utf-8-sig")
    # First line should be headers
    first_line = decoded.splitlines()[0]
    for h in THAI_HEADERS:
        assert h in first_line, f"Missing header: {h}"


# ── Router: import/export endpoints (mock DB) ─────────────────────────────────

def test_import_preview_unauthenticated():
    from unittest.mock import AsyncMock
    from fastapi.testclient import TestClient
    from web.main import app
    from web.database.engine import get_db

    async def mock_db():
        session = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    client = TestClient(app, raise_server_exceptions=False)
    # no auth cookie — should 401
    res = client.post("/api/import/preview", files={"file": ("test.xlsx", b"data", "application/octet-stream")})
    assert res.status_code == 401


def test_export_unauthenticated():
    from unittest.mock import AsyncMock
    from fastapi.testclient import TestClient
    from web.main import app
    from web.database.engine import get_db

    async def mock_db():
        session = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    client = TestClient(app, raise_server_exceptions=False)
    res = client.get("/api/export")
    assert res.status_code == 401


def test_import_wrong_extension():
    from unittest.mock import AsyncMock, patch
    from fastapi.testclient import TestClient
    from web.main import app
    from web.database.engine import get_db
    from web.dependencies import get_current_user

    async def mock_db():
        session = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    app.dependency_overrides[get_current_user] = lambda: {"id": 1, "username": "admin", "role": "admin", "is_active": True}
    client = TestClient(app, raise_server_exceptions=False)
    res = client.post("/api/import/preview", files={"file": ("test.pdf", b"data", "application/pdf")})
    assert res.status_code == 400
    app.dependency_overrides.pop(get_current_user, None)


# ── Run all ───────────────────────────────────────────────────────────────────

tests = [
    # Importer helpers
    ("_cell_str handles None/float/str", test_cell_str),
    ("parse_brand_model_country", test_parse_brand_model_country),
    ("parse_quantity defaults to 1", test_parse_quantity),
    ("parse_price handles commas", test_parse_price),
    ("_lookup_id exact + partial match", test_lookup_id),
    ("detect_format A vs B", test_detect_format),
    ("is_year_header", test_is_year_header),
    ("extract_fiscal_year", test_extract_fiscal_year),
    ("is_data_row validation", test_is_data_row),
    ("fiscal year from CE date", test_fiscal_year_from_date),
    ("get_preview_rows format", test_get_preview_rows),
    ("get_preview_rows respects max_rows", test_get_preview_rows_max),
    # Exporter
    ("export_csv_to_bytes has BOM + headers", test_export_csv_to_bytes),
    ("export_xlsx_to_buffer returns valid xlsx", test_export_xlsx_to_buffer),
    ("export empty rows works", test_export_empty),
    ("csv column order matches THAI_HEADERS", test_csv_columns_order),
    # Router auth guards
    ("POST /import/preview without auth - 401", test_import_preview_unauthenticated),
    ("GET /export without auth - 401", test_export_unauthenticated),
    ("POST /import/preview wrong extension - 400", test_import_wrong_extension),
]

print("=" * 55)
print("Phase 2 Tests")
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
