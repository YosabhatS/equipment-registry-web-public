"""
tests/frontend/conftest.py — fixtures for Playwright browser tests.

The FastAPI app is started in a background thread on port 18000 (so the
production port 8000 stays free). Test users are seeded via the existing
sync helpers from the parent conftest, and the test database itself is
guaranteed by tests/conftest.py's _setup_test_db fixture.
"""
import threading
import time

import httpx
import pytest
import uvicorn

# Importing the parent conftest helpers + side-effects (DATABASE_URL rewrite,
# settings load) — must happen before web.main is imported.
from ..conftest import (  # noqa: F401
    TEST_ADMIN_USER, TEST_ADMIN_PASS,
    TEST_PLAIN_USER, TEST_PLAIN_PASS,
    _setup_test_db, create_test_users,
    _sync_exec, _sync_fetchone, _upsert_user, cleanup_user,
)

_TEST_PORT = 18000
BASE_URL = f"http://127.0.0.1:{_TEST_PORT}"


@pytest.fixture(scope="session")
def app_server(_setup_test_db, create_test_users):
    """Start the FastAPI app in a daemon thread for Playwright to drive.

    Depends on _setup_test_db so the test database + migrations are ready,
    and on create_test_users so the seeded admin / plain user exist before
    the browser hits /api/auth/login.
    """
    from web.main import app  # imported after env is set up

    config = uvicorn.Config(app, host="127.0.0.1", port=_TEST_PORT,
                            log_level="warning", lifespan="on")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Poll until uvicorn answers — /api/auth/me returns 401 when unauth'd,
    # which is enough proof that the app is up and routes are mounted.
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            r = httpx.get(f"{BASE_URL}/api/auth/me", timeout=1)
            if r.status_code in (200, 401):
                break
        except Exception:
            time.sleep(0.2)
    else:
        raise RuntimeError("FastAPI test server did not become ready in 30s")

    yield BASE_URL

    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="session")
def base_url(app_server) -> str:
    """Convenience alias — most tests just need the URL.
    Session-scoped because pytest-base-url (a pytest-playwright transitive
    dep) verifies its own session-scoped base_url against this one."""
    return app_server


@pytest.fixture(autouse=True)
def _frontend_test_marker(request):
    """Auto-apply the `playwright` marker to every test in this package."""
    request.node.add_marker(pytest.mark.playwright)
