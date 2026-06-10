"""
test_real_files.py — integration tests using real Excel files from งานสารสนเทศ

Tests both Format A (.xls, 2568 budget list) and Format B (.xlsx, annual audit)
through the actual /api/import/preview and /api/import endpoints.

These tests cover the full parser pipeline end-to-end with production-like data.
They take longer than unit tests (~30–60 s) due to ~3,000 records per file.
"""
import pathlib
import pytest
from httpx import AsyncClient

from .conftest import _sync_exec, assert_test_db

pytestmark = pytest.mark.asyncio

TEST_DATA_DIR = pathlib.Path(__file__).parent / "test data"
FILE_A = TEST_DATA_DIR / "100012 งานสารสนเทศ งบประมาณ 2568-10-10-68.xls"
FILE_B = TEST_DATA_DIR / "งานสารสนเทศ (ตรวจครุภัณฑ์ประจำปี2568)---พิมพ์.xlsx"


def _cleanup_real_imports() -> None:
    """Delete all equipment whose registration_no is NOT a PYTEST-* test record.
    Calls assert_test_db() explicitly — defense-in-depth against the conftest
    guard being disabled or bypassed."""
    assert_test_db()
    _sync_exec("DELETE FROM equipment WHERE registration_no NOT LIKE 'PYTEST-%%'")


# ── Format A (.xls) — Preview ─────────────────────────────────────────────────

async def test_format_a_preview_parses_correctly(admin_client: AsyncClient):
    """Format A .xls file must be accepted and return at least 1 preview row."""
    data = FILE_A.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_A.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] > 0, "expected rows in preview"
    assert len(body["rows"]) > 0


async def test_format_a_preview_first_row_fields(admin_client: AsyncClient):
    """Format A preview first row must have the expected Thai column keys and
    registration_no 'M-00238-1/49' from the actual file."""
    data = FILE_A.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_A.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    first = rows[0]
    # Column keys returned by get_preview_rows() are Thai labels
    assert "ชื่อครุภัณฑ์" in first, f"missing column, got keys: {list(first.keys())}"
    assert "เลขทะเบียน" in first
    assert first["เลขทะเบียน"] == "M-00238-1/49"


async def test_format_a_preview_has_lookup_fields(admin_client: AsyncClient):
    """Format A preview rows must include acquisition method, fund type, status."""
    data = FILE_A.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_A.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200
    first = resp.json()["rows"][0]
    # These keys come from the parser's PREVIEW_FIELD_LABELS mapping
    assert "วิธีได้มา" in first
    assert "ประเภทเงิน" in first
    assert "สถานะ" in first


# ── Format B (.xlsx) — Preview ────────────────────────────────────────────────

async def test_format_b_preview_parses_correctly(admin_client: AsyncClient):
    """Format B .xlsx file must be accepted and return at least 1 preview row."""
    data = FILE_B.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_B.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] > 0, "expected rows in preview"
    assert len(body["rows"]) > 0


async def test_format_b_preview_first_row_fields(admin_client: AsyncClient):
    """Format B preview first row must map Tag Number → เลขทะเบียน = 'M-00558-24/56'."""
    data = FILE_B.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_B.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200
    rows = resp.json()["rows"]
    first = rows[0]
    assert "เลขทะเบียน" in first, f"missing column, got keys: {list(first.keys())}"
    assert first["เลขทะเบียน"] == "M-00558-24/56"


async def test_format_b_preview_has_lookup_fields(admin_client: AsyncClient):
    """Format B preview rows must include acquisition method, fund type, status."""
    data = FILE_B.read_bytes()
    resp = await admin_client.post(
        "/api/import/preview",
        files={"file": (FILE_B.name, data, "application/octet-stream")},
    )
    assert resp.status_code == 200
    first = resp.json()["rows"][0]
    assert "วิธีได้มา" in first
    assert "ประเภทเงิน" in first
    assert "สถานะ" in first


# ── Format A (.xls) — Full Import ────────────────────────────────────────────

async def test_format_a_import_inserts_records(admin_client: AsyncClient):
    """Format A full import must insert a substantial number of records with no errors."""
    _cleanup_real_imports()
    data = FILE_A.read_bytes()
    try:
        resp = await admin_client.post(
            "/api/import",
            files={"file": (FILE_A.name, data, "application/octet-stream")},
            timeout=120,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["imported"] > 100, f"expected >100 imported, got {body['imported']}"
        assert body["errors"] == [], f"unexpected errors: {body['errors'][:5]}"
    finally:
        _cleanup_real_imports()


async def test_format_a_import_skips_on_reimport(admin_client: AsyncClient):
    """Importing the same Format A file twice must skip all records on second run."""
    _cleanup_real_imports()
    data = FILE_A.read_bytes()
    try:
        # First import
        r1 = await admin_client.post(
            "/api/import",
            files={"file": (FILE_A.name, data, "application/octet-stream")},
            timeout=120,
        )
        assert r1.status_code == 200
        first_imported = r1.json()["imported"]
        assert first_imported > 0

        # Second import — all records already in DB
        r2 = await admin_client.post(
            "/api/import",
            files={"file": (FILE_A.name, data, "application/octet-stream")},
            timeout=120,
        )
        assert r2.status_code == 200
        body2 = r2.json()
        assert body2["imported"] == 0
        assert body2["skipped_db"] == first_imported
    finally:
        _cleanup_real_imports()


# ── Format B (.xlsx) — Full Import ───────────────────────────────────────────

async def test_format_b_import_inserts_records(admin_client: AsyncClient):
    """Format B full import must insert a substantial number of records with no errors."""
    _cleanup_real_imports()
    data = FILE_B.read_bytes()
    try:
        resp = await admin_client.post(
            "/api/import",
            files={"file": (FILE_B.name, data, "application/octet-stream")},
            timeout=120,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["imported"] > 100, f"expected >100 imported, got {body['imported']}"
        assert body["errors"] == [], f"unexpected errors: {body['errors'][:5]}"
    finally:
        _cleanup_real_imports()
