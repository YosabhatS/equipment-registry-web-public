"""
test_concurrency.py — race-condition tests using asyncio.gather to dispatch
multiple requests concurrently through the in-process ASGI client.

These exercise paths the sequential integration tests cannot reach:
- Two creates with the same registration_no racing → exactly one wins
- Two location-changing updates on the same equipment → both succeed,
  both produce a history row.
"""
import asyncio

import pytest
from httpx import AsyncClient

from .conftest import _sync_exec, _sync_fetchone

pytestmark = pytest.mark.asyncio


_RACE_REGNO = "PYTEST-RACE-001"


def _eq_payload(regno: str = _RACE_REGNO, **overrides) -> dict:
    base = {
        "registration_no": regno,
        "name":            "race-test equipment",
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


async def test_create_equipment_concurrent_same_regno(admin_client: AsyncClient):
    """F15 under real concurrency: two POSTs with the same registration_no
    dispatched in parallel must produce exactly one success and one rejection,
    and the DB must end up with exactly one row."""
    _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (_RACE_REGNO,))
    try:
        task1 = admin_client.post("/api/equipment", json=_eq_payload())
        task2 = admin_client.post("/api/equipment", json=_eq_payload())
        resp1, resp2 = await asyncio.gather(task1, task2)

        statuses = sorted([resp1.status_code, resp2.status_code])
        # Exactly one 201; the other must be a graceful 422 (not a 500).
        assert statuses[0] == 201, f"expected one 201, got {statuses}"
        assert statuses[1] in (400, 422), f"second create should be 4xx, got {statuses}"

        count = _sync_fetchone(
            "SELECT COUNT(*) FROM equipment WHERE registration_no = %s",
            (_RACE_REGNO,),
        )[0]
        assert count == 1, f"expected exactly 1 row, found {count}"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (_RACE_REGNO,))


async def test_update_equipment_concurrent_location_changes(admin_client: AsyncClient):
    """Two concurrent PUTs that each move the same equipment to a different
    building must both succeed; each move records its own location_history
    row (no rows lost to lost-update)."""
    regno = "PYTEST-RACE-LOC-001"
    _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (regno,))
    try:
        create = await admin_client.post(
            "/api/equipment", json=_eq_payload(regno=regno, building="อาคาร RACE A"),
        )
        assert create.status_code == 201, create.text
        eq_id = _sync_fetchone(
            "SELECT id FROM equipment WHERE registration_no = %s", (regno,)
        )[0]

        # Initial history row from the create above counts as 0 (no change to log)
        initial_history = _sync_fetchone(
            "SELECT COUNT(*) FROM equipment_location_history WHERE equipment_id = %s",
            (eq_id,),
        )[0]

        t1 = admin_client.put(f"/api/equipment/{eq_id}",
                              json=_eq_payload(regno=regno, building="อาคาร RACE B"))
        t2 = admin_client.put(f"/api/equipment/{eq_id}",
                              json=_eq_payload(regno=regno, building="อาคาร RACE C"))
        resp1, resp2 = await asyncio.gather(t1, t2)
        assert resp1.status_code == 200, resp1.text
        assert resp2.status_code == 200, resp2.text

        final_history = _sync_fetchone(
            "SELECT COUNT(*) FROM equipment_location_history WHERE equipment_id = %s",
            (eq_id,),
        )[0]
        # Both updates must produce history rows (at least 2 new entries since
        # both moved location, regardless of ordering).
        assert final_history - initial_history >= 2, (
            f"expected ≥2 new history rows, got {final_history - initial_history}"
        )
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (regno,))
        # %% escapes psycopg2's parameter placeholder so the literal % reaches PostgreSQL
        _sync_exec("DELETE FROM location WHERE building LIKE 'อาคาร RACE %%'")
