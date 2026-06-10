"""
Playwright E2E — end-to-end add equipment + verify via DB.
"""
from playwright.sync_api import Page, expect

from ..conftest import (
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    _sync_exec, _sync_fetchone,
)


_E2E_REGNO = "PYTEST-E2E-CRUD-001"


def _login_admin(page: Page, base_url: str) -> None:
    page.goto(base_url)
    page.wait_for_load_state("networkidle")
    page.locator("#app input").nth(0).fill(TEST_ADMIN_USER)
    page.locator('#app input[type="password"]').fill(TEST_ADMIN_PASS)
    page.get_by_role("button", name="เข้าสู่ระบบ").click()
    expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)


def test_add_equipment_creates_row(page: Page, base_url: str):
    """Open the AddPage form, fill the two required fields, submit, then
    verify the row landed in the database. The form has many inputs; the
    first two are registration_no and name in DOM order."""
    _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (_E2E_REGNO,))
    try:
        _login_admin(page, base_url)
        page.get_by_role("button", name="เพิ่มข้อมูล").click()

        # Wait for the AddPage to mount
        expect(page.get_by_text("เพิ่มครุภัณฑ์ใหม่")).to_be_visible(timeout=5000)

        # The first two inputs on the form are registration_no and name
        # (EquipmentForm renders them in that order with md:col-span-2).
        inputs = page.locator("#app input").filter(has_not=page.locator('[type="password"]'))
        inputs.nth(0).fill(_E2E_REGNO)
        inputs.nth(1).fill("E2E test equipment")

        # Exact match avoids the "บันทึกและเพิ่มต่อ" twin
        page.get_by_role("button", name="บันทึก", exact=True).click()

        # The new row must land in the DB regardless of which page the UI
        # transitioned to (the toast and back-to-search are nice-to-have).
        page.wait_for_timeout(1500)
        row = _sync_fetchone(
            "SELECT id FROM equipment WHERE registration_no = %s", (_E2E_REGNO,),
        )
        assert row is not None, "equipment row was not inserted after form submit"
    finally:
        _sync_exec("DELETE FROM equipment WHERE registration_no = %s", (_E2E_REGNO,))
