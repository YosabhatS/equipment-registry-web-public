"""
test_security.py — security headers, rate limiting, CORS, config validation.
"""
import pytest
from httpx import AsyncClient

from .conftest import TEST_ADMIN_USER, TEST_ADMIN_PASS

# NOTE: only async tests get the asyncio mark; sync tests are marked individually below.


# ── Security headers ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_security_headers_on_api_response(admin_client: AsyncClient):
    resp = await admin_client.get("/api/lookups")
    assert resp.status_code == 200
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-xss-protection") == "1; mode=block"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"


@pytest.mark.asyncio
async def test_security_headers_on_login(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("x-content-type-options") == "nosniff"


@pytest.mark.asyncio
async def test_security_headers_on_html(anon_client: AsyncClient):
    resp = await anon_client.get("/")
    assert resp.headers.get("x-frame-options") == "DENY"


# ── Rate limiting ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_login_rate_limit_triggers(anon_client: AsyncClient):
    from web.routers.auth import login as login_func
    assert hasattr(login_func, "_rate_limit_key") or hasattr(login_func, "__wrapped__"), \
        "Rate limiter not applied to login endpoint"


def test_change_password_rate_limit_applied():
    from web.routers.auth import change_pw
    assert hasattr(change_pw, "_rate_limit_key") or hasattr(change_pw, "__wrapped__"), \
        "Rate limiter not applied to change-password endpoint"


def test_reset_password_rate_limit_applied():
    from web.routers.users import reset_password
    assert hasattr(reset_password, "_rate_limit_key") or hasattr(reset_password, "__wrapped__"), \
        "Rate limiter not applied to reset-password endpoint"


@pytest.mark.asyncio
async def test_rate_limit_handler_registered(anon_client: AsyncClient):
    from slowapi.errors import RateLimitExceeded
    from web.main import app
    assert RateLimitExceeded in [type(k) for k in app.exception_handlers.keys()] or \
           any("RateLimitExceeded" in str(k) for k in app.exception_handlers.keys()), \
           "RateLimitExceeded handler not registered"


# ── CORS ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cors_allowed_origin(anon_client: AsyncClient):
    resp = await anon_client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:8000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert resp.status_code in (200, 204)


@pytest.mark.asyncio
async def test_cors_disallowed_origin(anon_client: AsyncClient):
    resp = await anon_client.options(
        "/api/auth/login",
        headers={
            "Origin": "http://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    acao = resp.headers.get("access-control-allow-origin", "")
    assert "evil.example.com" not in acao


# ── Cookie security ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cookies_are_set_on_login(anon_client: AsyncClient):
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
    assert resp.status_code == 200
    assert "access_token" in resp.cookies
    assert "refresh_token" in resp.cookies


def test_cookie_opts_uses_config_secure_flag():
    """_COOKIE_OPTS.secure must come from settings.secure_cookies, not hardcoded."""
    from web.routers.auth import _COOKIE_OPTS
    from web.config import settings
    assert _COOKIE_OPTS["secure"] == settings.secure_cookies


def test_cookie_samesite_is_strict():
    """SameSite=strict prevents CSRF — must not be weakened to 'lax'."""
    from web.routers.auth import _COOKIE_OPTS
    assert _COOKIE_OPTS["samesite"] == "strict"


def test_cookie_httponly_is_true():
    from web.routers.auth import _COOKIE_OPTS
    assert _COOKIE_OPTS["httponly"] is True


# ── Config / secret key ───────────────────────────────────────────────────────

def test_secret_key_validator_raises_in_production(monkeypatch):
    """Settings must raise ValueError when secret_key is dev default in production."""
    from web.config import Settings, _DEV_SECRET
    monkeypatch.setenv("SECRET_KEY", _DEV_SECRET)
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(Exception):
        Settings()


def test_pool_size_configured():
    """Production engine must have pool_size configured for concurrent users."""
    from web.database.engine import engine
    pool = engine.pool
    if hasattr(pool, "size"):
        assert pool.size() >= 5, "pool_size too small for multi-user load"


def test_seed_uses_bcrypt():
    """seed.py must use bcrypt hash_password, not legacy PBKDF2 _hash_password."""
    import inspect
    import web.database.seed as seed_module
    src = inspect.getsource(seed_module)
    assert "hash_password" in src, "seed.py must import hash_password (bcrypt)"
    assert "_hash_password" not in src, "seed.py must not use PBKDF2 _hash_password"


# ── Export rate limit + CSP ───────────────────────────────────────────────────

def test_export_rate_limit_applied():
    from web.routers.import_export import export
    assert hasattr(export, "_rate_limit_key") or hasattr(export, "__wrapped__"), \
        "Rate limiter not applied to export endpoint"


@pytest.mark.asyncio
async def test_security_headers_include_csp(admin_client: AsyncClient):
    resp = await admin_client.get("/api/lookups")
    assert resp.status_code == 200
    assert "content-security-policy" in resp.headers, "Content-Security-Policy header missing"


@pytest.mark.asyncio
async def test_refresh_rejects_inactive_user(anon_client: AsyncClient):
    """Deactivated users must not be able to refresh tokens."""
    import psycopg2
    from .conftest import _PG_DSN, _sync_exec, _upsert_user

    username = "pytest_refresh_inactive"
    password = "TestInactive999!"
    _upsert_user(username, password, "user")

    # Login to get tokens
    resp = await anon_client.post("/api/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    refresh_cookie = resp.cookies.get("refresh_token")
    assert refresh_cookie

    # Deactivate user
    _sync_exec("UPDATE users SET is_active = false WHERE username = %s", (username,))

    # Attempt refresh — must be rejected
    anon_client.cookies.set("refresh_token", refresh_cookie)
    resp2 = await anon_client.post("/api/auth/refresh")
    assert resp2.status_code == 401

    # Cleanup
    _sync_exec("DELETE FROM users WHERE username = %s", (username,))


# ── SPA fallback routing ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_spa_fallback_serves_html(anon_client: AsyncClient):
    """/some-vue-route must return 200 HTML (SPA fallback), not 404."""
    resp = await anon_client.get("/some-vue-route")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")


@pytest.mark.asyncio
async def test_api_unknown_path_returns_json_404(anon_client: AsyncClient):
    """/api/nonexistent must return JSON 404, not HTML (SPA fallback must exclude /api/)."""
    resp = await anon_client.get("/api/nonexistent-endpoint-xyz")
    assert resp.status_code == 404
    assert "application/json" in resp.headers.get("content-type", "")


# ── DB statement_timeout ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_statement_timeout_applied():
    """Each asyncpg connection must carry the configured PostgreSQL
    statement_timeout so slow queries are aborted instead of hanging."""
    from sqlalchemy import text
    from web.database.engine import AsyncSessionLocal
    from web.config import settings
    async with AsyncSessionLocal() as session:
        result = await session.execute(text("SHOW statement_timeout"))
        value = result.scalar_one()
    # PostgreSQL renders 30000ms as "30s"; parse to milliseconds for comparison
    if value.endswith("ms"):
        ms = int(value[:-2])
    elif value.endswith("s"):
        ms = int(float(value[:-1]) * 1000)
    else:
        ms = int(value)
    assert ms == settings.statement_timeout_ms, \
        f"statement_timeout {value} != configured {settings.statement_timeout_ms}ms"


# ── Rate limiter: X-Forwarded-For trust ──────────────────────────────────────

def test_rate_limit_keyfunc_uses_xff_when_proxy_trusted(monkeypatch):
    """When the peer IP is in settings.trusted_proxies, the rate-limit key
    must be the left-most X-Forwarded-For entry (the original client)."""
    from web.config import settings
    from web import limiter as limiter_mod

    class _FakeClient:
        host = "127.0.0.1"

    class _FakeReq:
        client = _FakeClient()
        headers = {"x-forwarded-for": "1.2.3.4, 10.0.0.1"}

    monkeypatch.setattr(settings, "trusted_proxies", ["127.0.0.1"])
    assert limiter_mod._client_ip(_FakeReq()) == "1.2.3.4"


def test_rate_limit_keyfunc_ignores_xff_when_proxy_untrusted(monkeypatch):
    """An XFF header from an untrusted peer must NOT be honoured — falls
    back to the raw client IP to prevent rate-limit spoofing."""
    from web.config import settings
    from web import limiter as limiter_mod

    class _FakeClient:
        host = "203.0.113.5"  # arbitrary public IP, not in trusted_proxies

    class _FakeReq:
        client = _FakeClient()
        headers = {"x-forwarded-for": "1.2.3.4"}

    monkeypatch.setattr(settings, "trusted_proxies", ["127.0.0.1"])
    assert limiter_mod._client_ip(_FakeReq()) == "203.0.113.5"


# ── Password byte-length validator (B1.1) ─────────────────────────────────────

@pytest.mark.asyncio
async def test_password_byte_length_rejects_long_thai(anon_client: AsyncClient):
    """รหัสภาษาไทย 30 ตัวอักษร (~90 bytes) ทะลุขีดจำกัด bcrypt 72-byte
    → ต้องโดน reject ที่ API ไม่ใช่ silently truncated"""
    long_thai_pw = "ก" * 30  # 30 * 3 = 90 bytes UTF-8
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": long_thai_pw})
    # 422 Pydantic validation error (not 401 unauthorized — must fail before hash)
    assert resp.status_code == 422
    body = resp.json()
    # error message ต้องระบุขีด 72 bytes ชัดเจน
    msg = str(body).lower()
    assert "72" in msg


@pytest.mark.asyncio
async def test_password_72_ascii_bytes_passes_validator(anon_client: AsyncClient):
    """ASCII password ที่ยาว 72 bytes พอดี (boundary) ต้องผ่าน validator
    (จะได้ 401 wrong_password — แต่ไม่ใช่ 422)"""
    pw_72 = "a" * 72
    resp = await anon_client.post("/api/auth/login",
                                  json={"username": TEST_ADMIN_USER, "password": pw_72})
    # ต้องไม่ใช่ 422 (validator pass) — ผลลัพธ์เป็น 401 wrong password
    assert resp.status_code != 422
