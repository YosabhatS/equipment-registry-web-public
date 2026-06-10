"""
Playwright E2E — login, wrong-password feedback, and the force_change_pw flow.

The app's HTML doesn't tie <label> elements to <input> via `for`/`id`, so we
use positional selectors (the login form has exactly two inputs in known
order) and adjacent-label selectors elsewhere.
"""
from playwright.sync_api import Page, expect

from ..conftest import (
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    _sync_exec, cleanup_user,
    hash_password,
)


def _login(page: Page, base_url: str, username: str, password: str) -> None:
    page.goto(base_url)
    page.wait_for_load_state("networkidle")
    page.locator("#app input").nth(0).fill(username)
    page.locator('#app input[type="password"]').fill(password)
    page.get_by_role("button", name="เข้าสู่ระบบ").click()


def test_login_success_shows_search_page(page: Page, base_url: str):
    """Valid credentials → NavBar visible, search controls rendered."""
    _login(page, base_url, TEST_ADMIN_USER, TEST_ADMIN_PASS)
    expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)
    expect(page.get_by_placeholder("ค้นหาเลขทะเบียน ชื่อ ยี่ห้อ...")).to_be_visible()


def test_login_wrong_password_shows_error(page: Page, base_url: str):
    """Bad password keeps the user on the login form and surfaces an error."""
    _login(page, base_url, TEST_ADMIN_USER, "THIS_IS_WRONG_999")
    expect(page.locator(".bg-red-50").first).to_be_visible(timeout=10000)
    # Still on the login screen — the NavBar search button must NOT appear.
    expect(page.get_by_role("button", name="ค้นหา")).to_have_count(0)


def test_force_change_pw_flow_then_search(page: Page, base_url: str):
    """A user with force_change_pw=True is sent to /force_pw; setting a new
    password lands them on the search page."""
    uname = "pytest_pw_e2e"
    initial = "InitPw1!"
    new_pw = "NewPw2@"

    cleanup_user(uname)
    _sync_exec(
        """
        INSERT INTO users (username, password, role, force_change_pw, is_active)
        VALUES (%s, %s, 'user', true, true)
        """,
        (uname, hash_password(initial)),
    )
    try:
        _login(page, base_url, uname, initial)
        expect(page.get_by_text("กรุณาเปลี่ยนรหัสผ่าน")).to_be_visible(timeout=10000)

        # Wait for all three password inputs to be present before filling
        pw_inputs = page.locator('#app input[type="password"]')
        expect(pw_inputs).to_have_count(3, timeout=5000)
        pw_inputs.nth(0).fill(initial)
        pw_inputs.nth(1).fill(new_pw)
        pw_inputs.nth(2).fill(new_pw)
        page.get_by_role("button", name="เปลี่ยนรหัสผ่าน").click()

        expect(page.get_by_role("button", name="ค้นหา")).to_be_visible(timeout=10000)
    finally:
        cleanup_user(uname)
