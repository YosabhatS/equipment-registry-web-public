"""
Playwright E2E — navigation flows: search filter input, logout.
"""
from playwright.sync_api import Page, expect

from ..conftest import TEST_ADMIN_USER, TEST_ADMIN_PASS


def _login_admin(page: Page, base_url: str) -> None:
    page.goto(base_url)
    page.wait_for_load_state("networkidle")
    page.locator("#app input").nth(0).fill(TEST_ADMIN_USER)
    page.locator('#app input[type="password"]').fill(TEST_ADMIN_PASS)
    page.get_by_role("button", name="เข้าสู่ระบบ").click()
    expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)


def test_search_input_accepts_text(page: Page, base_url: str):
    """Search box must be visible and accept user input. The debounced fetch
    behind it is best-effort; the contract we care about here is the input
    itself."""
    _login_admin(page, base_url)
    box = page.get_by_placeholder("ค้นหาเลขทะเบียน ชื่อ ยี่ห้อ...")
    box.fill("PYTEST-NOTEXIST")
    expect(box).to_have_value("PYTEST-NOTEXIST")


def test_logout_returns_to_login(page: Page, base_url: str):
    """Clicking 'ออกจากระบบ' must take the user back to the login form."""
    _login_admin(page, base_url)
    page.get_by_role("button", name="ออกจากระบบ").click()
    expect(page.get_by_role("button", name="เข้าสู่ระบบ")).to_be_visible(timeout=10000)
    expect(page.get_by_role("button", name="ค้นหา")).to_have_count(0)
