"""
Playwright E2E — reset-database multi-step UI flow.

Covers: role gating, full happy path through warn → challenge → confirm → done,
phrase mismatch disables submit, cancel-at-warn does not call the backend.
"""
from playwright.sync_api import Page, Route, expect

from ..conftest import (
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    TEST_PLAIN_USER, TEST_PLAIN_PASS,
    _sync_exec, _sync_fetchone,
)

REQUIRED_PHRASE = "ลบฐานข้อมูลครุภัณฑ์ทั้งหมด"


def _login(page: Page, base_url: str, user: str, pw: str) -> None:
    page.goto(base_url)
    page.wait_for_load_state("networkidle")
    page.locator("#app input").nth(0).fill(user)
    page.locator('#app input[type="password"]').fill(pw)
    page.get_by_role("button", name="เข้าสู่ระบบ").click()
    expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)


def _go_to_settings(page: Page) -> None:
    page.get_by_role("button", name="ตั้งค่า").click()
    expect(page.get_by_role("heading", name="เปลี่ยนรหัสผ่าน")).to_be_visible(timeout=5000)


def _cleanup_reset_state() -> None:
    """Best-effort cleanup so leftover rows from a previous run don't break us."""
    _sync_exec("DELETE FROM reset_db_requests")


def test_reset_db_button_hidden_for_non_admin(page: Page, base_url: str):
    """The destructive section must not render for a non-admin user."""
    _login(page, base_url, TEST_PLAIN_USER, TEST_PLAIN_PASS)
    _go_to_settings(page)
    expect(page.locator('[data-testid="open-reset-warn"]')).to_have_count(0)


def test_reset_db_phrase_mismatch_disables_submit(page: Page, base_url: str):
    """In the challenge step, the 'ขออนุมัติลบ' button stays disabled while the
    confirmation phrase doesn't match exactly."""
    _cleanup_reset_state()
    _login(page, base_url, TEST_ADMIN_USER, TEST_ADMIN_PASS)
    _go_to_settings(page)
    page.locator('[data-testid="open-reset-warn"]').click()
    page.locator('[data-testid="reset-go-challenge"]').click()

    page.locator('[data-testid="reset-phrase"]').fill("ลบไม่ตรง")
    page.locator('[data-testid="reset-reason"]').fill("เหตุผลทดสอบยาวพอ")
    page.locator('[data-testid="reset-password"]').fill(TEST_ADMIN_PASS)
    expect(page.locator('[data-testid="reset-submit-request"]')).to_be_disabled()


def test_reset_db_cancel_at_warn_no_backend_call(page: Page, base_url: str):
    """Clicking 'ยกเลิก' on the first warning modal closes it and never hits
    /reset-database/request."""
    _cleanup_reset_state()
    _login(page, base_url, TEST_ADMIN_USER, TEST_ADMIN_PASS)
    _go_to_settings(page)

    hit = {"count": 0}

    def _spy(route: Route):
        hit["count"] += 1
        route.continue_()

    page.route("**/api/users/admin/reset-database/**", _spy)
    page.locator('[data-testid="open-reset-warn"]').click()
    page.locator('[data-testid="reset-cancel-warn"]').click()
    expect(page.locator('[data-testid="reset-cancel-warn"]')).to_have_count(0)
    assert hit["count"] == 0


def test_reset_db_full_happy_path(page: Page, base_url: str):
    """Full multi-step flow: warn → challenge → confirm → execute. After
    success, /api/equipment returns total=0 and a reset_db_execute audit
    row is the latest one."""
    _cleanup_reset_state()
    _login(page, base_url, TEST_ADMIN_USER, TEST_ADMIN_PASS)

    # Seed one equipment so expected_count > 0 (via API, faster than UI)
    import httpx
    cookies = page.context.cookies()
    cookies_dict = {c["name"]: c["value"] for c in cookies}
    httpx.post(
        f"{base_url}/api/equipment",
        cookies=cookies_dict,
        json={
            "registration_no": "PYTEST-RDB-E2E",
            "name": "ครุภัณฑ์ทดสอบ E2E reset", "quantity": 1, "unit": "เครื่อง",
            "unit_price": 100, "fiscal_year": 2568,
        },
        timeout=10,
    )

    _go_to_settings(page)
    page.locator('[data-testid="open-reset-warn"]').click()
    page.locator('[data-testid="reset-go-challenge"]').click()
    page.locator('[data-testid="reset-phrase"]').fill(REQUIRED_PHRASE)
    page.locator('[data-testid="reset-reason"]').fill("ทดสอบ E2E happy path ของการลบฐานข้อมูล")
    page.locator('[data-testid="reset-password"]').fill(TEST_ADMIN_PASS)
    page.locator('[data-testid="reset-submit-request"]').click()

    # Confirm step appears with expected_count visible
    expect(page.locator('[data-testid="reset-expected-count"]')).to_be_visible(timeout=5000)
    # Cool-down is 0 in tests so the execute button enables immediately
    expect(page.locator('[data-testid="reset-submit-execute"]')).to_be_enabled(timeout=3000)
    page.locator('[data-testid="reset-submit-execute"]').click()

    # Verify backend state via httpx using browser's session cookies
    page.wait_for_timeout(1500)
    r = httpx.get(f"{base_url}/api/equipment", cookies=cookies_dict, timeout=10)
    assert r.status_code == 200
    assert r.json()["total"] == 0

    # Latest audit must be reset_db_execute
    last_action = _sync_fetchone(
        "SELECT action FROM audit_log ORDER BY id DESC LIMIT 1"
    )[0]
    assert last_action == "reset_db_execute"
