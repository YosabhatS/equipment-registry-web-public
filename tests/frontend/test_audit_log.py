"""
Playwright E2E — admin AuditLogPage: rendering, filter, CSV download.
"""
from playwright.sync_api import Page, expect, Route

from ..conftest import TEST_ADMIN_USER, TEST_ADMIN_PASS


def _login_admin(page: Page, base_url: str) -> None:
    page.goto(base_url)
    page.wait_for_load_state("networkidle")
    page.locator("#app input").nth(0).fill(TEST_ADMIN_USER)
    page.locator('#app input[type="password"]').fill(TEST_ADMIN_PASS)
    page.get_by_role("button", name="เข้าสู่ระบบ").click()
    expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)


def _go_to_audit(page: Page) -> None:
    page.get_by_role("button", name="บันทึกกิจกรรม").click()
    expect(page.get_by_role("heading", name="บันทึกกิจกรรม")).to_be_visible(timeout=5000)


def test_audit_log_visible_to_admin(page: Page, base_url: str):
    """Admin can open the audit-log page and see at least one row (their own
    login row exists because _login_admin just succeeded)."""
    _login_admin(page, base_url)
    _go_to_audit(page)
    # The action badge cell renders inside <tbody> — scope to the table to avoid
    # matching the <option> with the same Thai label in the filter dropdown.
    badge = page.locator('tbody span:has-text("เข้าสู่ระบบ")').first
    expect(badge).to_be_visible(timeout=5000)


def test_audit_log_filter_by_action(page: Page, base_url: str):
    """Selecting an action in the filter and pressing ค้นหา must restrict
    the rows: every visible badge becomes that label."""
    _login_admin(page, base_url)
    _go_to_audit(page)

    # Select "login" in the filter
    page.locator("#app select").first.select_option("login")
    # The filter card's submit button is distinguished by class="flex-1"
    page.locator('button.flex-1:has-text("ค้นหา")').click()
    page.wait_for_timeout(500)

    # In the table body, the only badge label should be "เข้าสู่ระบบ"; none of
    # the other action labels should appear in <tbody>.
    forbidden = ["ออกจากระบบ", "นำเข้า", "สร้าง", "แก้ไข", "ลบ"]
    for label in forbidden:
        count = page.locator(f'tbody span:has-text("{label}")').count()
        assert count == 0, f"unexpected badge '{label}' visible after action=login filter"
    # And at least one expected badge remains.
    expect(page.locator('tbody span:has-text("เข้าสู่ระบบ")').first).to_be_visible()


def test_audit_log_csv_export_triggers_download(page: Page, base_url: str):
    """Clicking Export CSV must trigger a fetch of /api/admin/audit-log/export
    whose response carries the RFC 5987-encoded Thai filename header."""
    _login_admin(page, base_url)
    _go_to_audit(page)

    captured = {"hit": False, "disposition": ""}

    def _intercept(route: Route):
        response = route.fetch()
        captured["hit"] = True
        captured["disposition"] = response.headers.get("content-disposition", "")
        route.fulfill(response=response)

    page.route("**/api/admin/audit-log/export*", _intercept)
    page.get_by_role("button", name="Export CSV").click()
    page.wait_for_timeout(2000)

    assert captured["hit"], "Export CSV did not call /api/admin/audit-log/export"
    assert "UTF-8''" in captured["disposition"], \
        f"Expected RFC 5987 filename header, got: {captured['disposition']!r}"
