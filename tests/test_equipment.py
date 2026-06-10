"""
test_equipment.py — comprehensive tests for /api/equipment/* endpoints

Covers: search/filter/sort/pagination, CRUD, duplicate detection,
        location history, auth guards.
"""
import pytest
from httpx import AsyncClient

from .conftest import cleanup_equipment

pytestmark = pytest.mark.asyncio

_PREFIX = "PYTEST-EQ-"


def _payload(suffix: str = "001", **overrides) -> dict:
    base = {
        "registration_no":       f"{_PREFIX}{suffix}",
        "name":                  f"ครุภัณฑ์ทดสอบ {suffix}",
        "description":           "สร้างโดย pytest",
        "brand":                 "TestBrand",
        "model":                 "TestModel",
        "country_of_origin":     "Thailand",
        "quantity":              1,
        "unit":                  "เครื่อง",
        "unit_price":            12345.50,
        "fiscal_year":           2567,
        "acquisition_method_id": None,
        "fund_type_id":          None,
        "status_id":             None,
        "current_location_id":   None,
    }
    base.update(overrides)
    return base


# ── Search / listing ──────────────────────────────────────────────────────────

async def test_search_returns_paginated_result(admin_client: AsyncClient):
    resp = await admin_client.get("/api/equipment")
    assert resp.status_code == 200
    data = resp.json()
    assert "rows" in data
    assert "total" in data
    assert "total_pages" in data
    assert "page" in data
    assert isinstance(data["rows"], list)


async def test_search_pagination_limit(admin_client: AsyncClient):
    resp = await admin_client.get("/api/equipment?page=0")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["rows"]) <= 50  # at most PAGE_SIZE per page
    assert data["page"] == 0


async def test_search_by_name(admin_client: AsyncClient):
    regno = f"{_PREFIX}SEARCH"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("SEARCH", name="ค้นหาพิเศษXYZ"))
    try:
        resp = await admin_client.get("/api/equipment?q=ค้นหาพิเศษXYZ")
        assert resp.status_code == 200
        rows = resp.json()["rows"]
        assert any(r["registration_no"] == regno for r in rows)
    finally:
        cleanup_equipment(regno)


async def test_search_by_registration_no(admin_client: AsyncClient):
    regno = f"{_PREFIX}SRCH2"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("SRCH2"))
    try:
        resp = await admin_client.get(f"/api/equipment?q={regno}")
        assert resp.status_code == 200
        assert any(r["registration_no"] == regno for r in resp.json()["rows"])
    finally:
        cleanup_equipment(regno)


async def test_search_filter_fiscal_year(admin_client: AsyncClient):
    regno = f"{_PREFIX}FY2500"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("FY2500", fiscal_year=2500))
    try:
        resp = await admin_client.get("/api/equipment?fiscal_year=2500")
        assert resp.status_code == 200
        rows = resp.json()["rows"]
        assert all(r["fiscal_year"] == 2500 for r in rows)
        assert any(r["registration_no"] == regno for r in rows)
    finally:
        cleanup_equipment(regno)


async def test_search_no_results(admin_client: AsyncClient):
    resp = await admin_client.get("/api/equipment?q=XYZNOTEXIST999888777")
    assert resp.status_code == 200
    assert resp.json()["total"] == 0
    assert resp.json()["rows"] == []


async def test_search_sql_injection_returns_empty(admin_client: AsyncClient):
    """SQL injection payload must be treated as a literal search string, not break the query."""
    payloads = [
        "' OR '1'='1",
        "'; DROP TABLE equipment; --",
        "1; SELECT * FROM users --",
    ]
    for payload in payloads:
        resp = await admin_client.get(f"/api/equipment?q={payload}")
        assert resp.status_code == 200, f"Injection payload caused error: {payload!r}"
        assert "rows" in resp.json()


async def test_search_sort_asc_desc(admin_client: AsyncClient):
    resp_asc = await admin_client.get("/api/equipment?order_by=e.id&order_dir=ASC&limit=5")
    resp_desc = await admin_client.get("/api/equipment?order_by=e.id&order_dir=DESC&limit=5")
    assert resp_asc.status_code == 200
    assert resp_desc.status_code == 200
    ids_asc = [r["id"] for r in resp_asc.json()["rows"]]
    ids_desc = [r["id"] for r in resp_desc.json()["rows"]]
    # If there are records, desc list should start with higher ids
    if len(ids_asc) >= 2 and len(ids_desc) >= 2:
        assert ids_asc[0] <= ids_asc[-1]
        assert ids_desc[0] >= ids_desc[-1]


# ── Create ────────────────────────────────────────────────────────────────────

async def test_create_success(admin_client: AsyncClient):
    regno = f"{_PREFIX}CREATE1"
    cleanup_equipment(regno)
    try:
        resp = await admin_client.post("/api/equipment", json=_payload("CREATE1"))
        assert resp.status_code == 201
    finally:
        cleanup_equipment(regno)


async def test_create_missing_name(admin_client: AsyncClient):
    p = _payload("BADNAME")
    p["name"] = ""
    resp = await admin_client.post("/api/equipment", json=p)
    assert resp.status_code in (400, 422)


async def test_create_missing_registration_no(admin_client: AsyncClient):
    p = _payload("BADREG")
    p["registration_no"] = ""
    resp = await admin_client.post("/api/equipment", json=p)
    assert resp.status_code in (400, 422)


async def test_create_duplicate_registration_no(admin_client: AsyncClient):
    regno = f"{_PREFIX}DUP"
    cleanup_equipment(regno)
    try:
        r1 = await admin_client.post("/api/equipment", json=_payload("DUP"))
        assert r1.status_code == 201
        r2 = await admin_client.post("/api/equipment", json=_payload("DUP"))
        assert r2.status_code in (400, 422)
    finally:
        cleanup_equipment(regno)


async def test_create_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.post("/api/equipment", json=_payload("AUTHCHECK"))
    assert resp.status_code == 401


# ── Read ──────────────────────────────────────────────────────────────────────

async def test_get_by_id(admin_client: AsyncClient):
    regno = f"{_PREFIX}GETID"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("GETID"))
    try:
        search = await admin_client.get(f"/api/equipment?q={regno}")
        eq_id = search.json()["rows"][0]["id"]
        resp = await admin_client.get(f"/api/equipment/{eq_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["registration_no"] == regno
        assert "acquisition_method_name" in data
        assert "status_name" in data
    finally:
        cleanup_equipment(regno)


async def test_get_nonexistent(admin_client: AsyncClient):
    resp = await admin_client.get("/api/equipment/999999999")
    assert resp.status_code == 404


async def test_get_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.get("/api/equipment/1")
    assert resp.status_code == 401


# ── Update ────────────────────────────────────────────────────────────────────

async def test_update_name(admin_client: AsyncClient):
    regno = f"{_PREFIX}UPD1"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("UPD1"))
    try:
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
        resp = await admin_client.put(f"/api/equipment/{eq_id}", json=_payload("UPD1", name="ชื่อใหม่"))
        assert resp.status_code == 200
        detail = await admin_client.get(f"/api/equipment/{eq_id}")
        assert detail.json()["name"] == "ชื่อใหม่"
    finally:
        cleanup_equipment(regno)


async def test_update_price_and_year(admin_client: AsyncClient):
    regno = f"{_PREFIX}UPD2"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("UPD2"))
    try:
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
        resp = await admin_client.put(f"/api/equipment/{eq_id}",
                                      json=_payload("UPD2", unit_price=99999.99, fiscal_year=2568))
        assert resp.status_code == 200
        detail = await admin_client.get(f"/api/equipment/{eq_id}")
        assert float(detail.json()["unit_price"]) == pytest.approx(99999.99, rel=1e-4)
        assert detail.json()["fiscal_year"] == 2568
    finally:
        cleanup_equipment(regno)


async def test_update_nonexistent(admin_client: AsyncClient):
    resp = await admin_client.put("/api/equipment/999999999", json=_payload("GHOST"))
    assert resp.status_code == 404


async def test_update_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.put("/api/equipment/1", json=_payload("AUTHCHK"))
    assert resp.status_code == 401


# ── Delete ────────────────────────────────────────────────────────────────────

async def test_delete_success(admin_client: AsyncClient):
    regno = f"{_PREFIX}DEL1"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("DEL1"))
    eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
    resp = await admin_client.delete(f"/api/equipment/{eq_id}")
    assert resp.status_code == 200
    assert (await admin_client.get(f"/api/equipment/{eq_id}")).status_code == 404


async def test_delete_nonexistent(admin_client: AsyncClient):
    resp = await admin_client.delete("/api/equipment/999999999")
    assert resp.status_code == 404


async def test_delete_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.delete("/api/equipment/1")
    assert resp.status_code == 401


# ── Location history ──────────────────────────────────────────────────────────

async def test_location_history_empty(admin_client: AsyncClient):
    regno = f"{_PREFIX}HIST1"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("HIST1"))
    try:
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
        resp = await admin_client.get(f"/api/equipment/{eq_id}/history")
        assert resp.status_code == 200
        assert isinstance(resp.json(), list)
    finally:
        cleanup_equipment(regno)


async def test_update_records_location_history(admin_client: AsyncClient):
    """Moving equipment to a new building must create a location history row."""
    regno = f"{_PREFIX}HIST2"
    cleanup_equipment(regno)
    await admin_client.post("/api/equipment", json=_payload("HIST2"))
    try:
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]

        # First move
        resp = await admin_client.put(f"/api/equipment/{eq_id}",
                                      json=_payload("HIST2", building="อาคารทดสอบประวัติ"))
        assert resp.status_code == 200

        history = (await admin_client.get(f"/api/equipment/{eq_id}/history")).json()
        assert len(history) >= 1
        assert history[0]["building"] == "อาคารทดสอบประวัติ"

        # Second move to different building — should add another history entry
        resp2 = await admin_client.put(f"/api/equipment/{eq_id}",
                                       json=_payload("HIST2", building="อาคารสอง"))
        assert resp2.status_code == 200

        history2 = (await admin_client.get(f"/api/equipment/{eq_id}/history")).json()
        assert len(history2) >= 2
    finally:
        cleanup_equipment(regno)


# ── Lookups endpoint ──────────────────────────────────────────────────────────

async def test_lookups_returns_all_keys(admin_client: AsyncClient):
    resp = await admin_client.get("/api/lookups")
    assert resp.status_code == 200
    data = resp.json()
    for key in ("acquisition_methods", "fund_types", "statuses", "locations", "fiscal_years"):
        assert key in data, f"missing key: {key}"


async def test_lookups_requires_auth(anon_client: AsyncClient):
    resp = await anon_client.get("/api/lookups")
    assert resp.status_code == 401


# ── Search filter coverage ────────────────────────────────────────────────────

async def test_search_filter_status_id(admin_client: AsyncClient):
    """status_id filter must return 200 (valid param accepted)."""
    resp = await admin_client.get("/api/equipment?status_id=1")
    assert resp.status_code == 200
    data = resp.json()
    assert "rows" in data


async def test_search_filter_invalid_fiscal_year(admin_client: AsyncClient):
    """fiscal_year outside [2540, 2650] must be rejected with 422."""
    resp = await admin_client.get("/api/equipment?fiscal_year=1990")
    assert resp.status_code == 422

    resp2 = await admin_client.get("/api/equipment?fiscal_year=9999")
    assert resp2.status_code == 422


# ── Location history auth ─────────────────────────────────────────────────────

async def test_location_history_requires_auth(anon_client: AsyncClient):
    """Unauthenticated request to history endpoint must return 401."""
    resp = await anon_client.get("/api/equipment/1/history")
    assert resp.status_code == 401


# ── POST /api/locations ───────────────────────────────────────────────────────

async def test_location_create(admin_client: AsyncClient):
    """Creating a new location must return the building name and an id."""
    building = "PYTEST-อาคารทดสอบ"
    resp = await admin_client.post("/api/locations", json={"building": building})
    assert resp.status_code == 200
    data = resp.json()
    assert data["building"] == building
    assert isinstance(data["id"], int)


async def test_location_create_is_idempotent(admin_client: AsyncClient):
    """Posting the same building twice must return the same location id (upsert)."""
    building = "PYTEST-อาคารซ้ำ"
    r1 = await admin_client.post("/api/locations", json={"building": building})
    r2 = await admin_client.post("/api/locations", json={"building": building})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["id"] == r2.json()["id"]


# ── F9: ILIKE wildcard escaping ──────────────────────────────────────────────

async def test_search_escapes_percent_wildcard(admin_client: AsyncClient):
    """A literal '%' in the search query must not act as a SQL LIKE wildcard."""
    regno_pct = f"{_PREFIX}PCT%LIT"      # contains literal %
    regno_other = f"{_PREFIX}PCTXLIT"    # would match if % were a wildcard
    try:
        for r in (regno_pct, regno_other):
            resp = await admin_client.post("/api/equipment", json=_payload(suffix=r[len(_PREFIX):]))
            assert resp.status_code == 201, resp.text

        # Search for "PCT%" — should match only the literal-% row
        resp = await admin_client.get(f"/api/equipment?q={_PREFIX}PCT%25")  # %25 = '%'
        assert resp.status_code == 200
        regnos = [r["registration_no"] for r in resp.json()["rows"]]
        assert regno_pct in regnos
        assert regno_other not in regnos, "literal '%' must not match 'PCTX...'"
    finally:
        cleanup_equipment(regno_pct)
        cleanup_equipment(regno_other)


# ── F14: location history logs "clear location" ──────────────────────────────

async def test_update_records_location_history_on_clear(admin_client: AsyncClient):
    """Setting building to '' (or omitting) after it was set must record a
    history row with note='ลบที่อยู่' and location_id NULL."""
    regno = f"{_PREFIX}CLEARLOC"
    cleanup_equipment(regno)
    try:
        # Create with a building
        c = await admin_client.post("/api/equipment", json=_payload(suffix="CLEARLOC", building="อาคาร CLEAR"))
        assert c.status_code == 201, c.text
        list_resp = await admin_client.get(f"/api/equipment?q={regno}")
        eq_id = list_resp.json()["rows"][0]["id"]

        # Clear the building
        upd = await admin_client.put(f"/api/equipment/{eq_id}",
                                     json=_payload(suffix="CLEARLOC", building=""))
        assert upd.status_code == 200, upd.text

        hist = await admin_client.get(f"/api/equipment/{eq_id}/history")
        assert hist.status_code == 200
        rows = hist.json()
        assert len(rows) >= 1
        clear_row = [r for r in rows if r["location_id"] is None]
        assert clear_row, "expected a clear-location history row"
        assert clear_row[0]["note"] == "ลบที่อยู่"
    finally:
        cleanup_equipment(regno)


# ── F13: location history records the editing user ───────────────────────────

async def test_location_history_records_user_id(admin_client: AsyncClient):
    """A location change must be tagged with the user_id of the editor."""
    from .conftest import _sync_fetchone, TEST_ADMIN_USER
    regno = f"{_PREFIX}HISTUSER"
    cleanup_equipment(regno)
    try:
        await admin_client.post("/api/equipment", json=_payload(suffix="HISTUSER", building="อาคาร H1"))
        list_resp = await admin_client.get(f"/api/equipment?q={regno}")
        eq_id = list_resp.json()["rows"][0]["id"]

        # Move to a new building
        await admin_client.put(f"/api/equipment/{eq_id}",
                               json=_payload(suffix="HISTUSER", building="อาคาร H2"))

        hist = await admin_client.get(f"/api/equipment/{eq_id}/history")
        rows = hist.json()
        # The first (newest) row should be the move to H2 and carry user_username
        latest = rows[0]
        assert latest.get("user_username") == TEST_ADMIN_USER
    finally:
        cleanup_equipment(regno)


# ── F12: empty display_name normalised to NULL ───────────────────────────────

async def test_empty_display_name_becomes_null(admin_client: AsyncClient):
    """PUT /api/users/{id} with display_name='' must store NULL, not ''."""
    from .conftest import _sync_fetchone, cleanup_user
    cleanup_user("pytest_emptyname")
    create = await admin_client.post("/api/users", json={
        "username": "pytest_emptyname",
        "password": "EmptyName1!",
        "role": "user",
        "display_name": "Initial",
    })
    uid = create.json()["id"]
    try:
        upd = await admin_client.put(f"/api/users/{uid}", json={"display_name": ""})
        assert upd.status_code == 200, upd.text
        row = _sync_fetchone("SELECT display_name FROM users WHERE id = %s", (uid,))
        assert row[0] is None, f"display_name='' should be stored as NULL, got {row[0]!r}"
    finally:
        await admin_client.delete(f"/api/users/{uid}")


# ── B3.1: save_equipment writes initial location history ──────────────────────

async def test_create_equipment_writes_initial_location_history(admin_client: AsyncClient):
    """สร้างครุภัณฑ์ใหม่ที่มี building → history ต้องบันทึก 1 row ที่ to=loc_id (with note='สร้างครุภัณฑ์')"""
    regno = f"{_PREFIX}HISTNEW"
    cleanup_equipment(regno)
    payload = _payload("HISTNEW", building="อาคารแรกของครุภัณฑ์")
    try:
        resp = await admin_client.post("/api/equipment", json=payload)
        assert resp.status_code == 201, resp.text
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
        history = (await admin_client.get(f"/api/equipment/{eq_id}/history")).json()
        assert len(history) == 1, f"expected 1 initial history row, got {len(history)}"
        assert history[0]["building"] == "อาคารแรกของครุภัณฑ์"
    finally:
        cleanup_equipment(regno)


async def test_create_equipment_no_location_no_history(admin_client: AsyncClient):
    """ครุภัณฑ์ใหม่ที่ไม่มี building ต้องไม่มี history row (None location ไม่ track)"""
    regno = f"{_PREFIX}HISTNULL"
    cleanup_equipment(regno)
    try:
        resp = await admin_client.post("/api/equipment", json=_payload("HISTNULL"))
        assert resp.status_code == 201
        eq_id = (await admin_client.get(f"/api/equipment?q={regno}")).json()["rows"][0]["id"]
        history = (await admin_client.get(f"/api/equipment/{eq_id}/history")).json()
        assert history == []
    finally:
        cleanup_equipment(regno)
