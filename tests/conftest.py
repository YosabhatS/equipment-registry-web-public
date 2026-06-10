"""
conftest.py — shared fixtures for the web test suite

Key design decisions:
- get_db is overridden with NullPool so every request gets a fresh asyncpg
  connection in the current event loop (avoids "Future attached to a different
  loop" error when pytest-asyncio creates a new loop per test function).
- Test users are created/reset synchronously via psycopg2 once per session.
- LOGIN_RATE_LIMIT is relaxed to 10 000/minute before any imports so the
  @limiter.limit() decorator on auth.py captures the relaxed value.
- DATABASE_URL is auto-rewritten to a *_test database before web.config is
  imported, so production data can never be touched by destructive cleanups
  (e.g. test_real_files.py DELETE FROM equipment ...). Set PYTEST_ALLOW_PROD_DB=1
  to opt out (but assert_test_db() will still reject DSNs without 'test' in the
  db name unless explicitly allowed).
"""
import os

# ── Auto-rewrite DATABASE_URL to a test database ─────────────────────────────
# Run BEFORE `from web.config import settings` so the Settings instance picks
# up the rewritten value.
_orig_dsn = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@db:5432/equipment_db",
)
if os.environ.get("PYTEST_ALLOW_PROD_DB") != "1":
    _base, _sep, _tail = _orig_dsn.rpartition("/")
    _db_name, _qsep, _qs = _tail.partition("?")
    if "test" not in _db_name.lower():
        _db_name = f"{_db_name}_test"
    os.environ["DATABASE_URL"] = f"{_base}{_sep}{_db_name}{_qsep}{_qs}"

os.environ.setdefault("LOGIN_RATE_LIMIT", "10000/minute")
os.environ.setdefault("CHANGE_PASSWORD_RATE_LIMIT", "10000/minute")
os.environ.setdefault("RESET_PASSWORD_RATE_LIMIT", "10000/minute")
os.environ.setdefault("IMPORT_RATE_LIMIT", "10000/hour")
os.environ.setdefault("IMPORT_PREVIEW_RATE_LIMIT", "10000/hour")
os.environ.setdefault("EXPORT_RATE_LIMIT", "10000/hour")
os.environ.setdefault("RESET_DB_REQUEST_RATE_LIMIT", "10000/minute")
os.environ.setdefault("RESET_DB_EXECUTE_RATE_LIMIT", "10000/minute")
os.environ.setdefault("ALLOW_RESET_DB", "true")
os.environ.setdefault("RESET_DB_COOLDOWN_SECONDS", "0")   # disable cool-down in tests by default
os.environ.setdefault("RESET_DB_TOKEN_TTL_SECONDS", "300")
os.environ.setdefault("ALLOWED_ORIGINS", '["http://localhost:8000","http://localhost:3000"]')

import psycopg2
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from web.config import settings
from web.database.engine import get_db
from web.database.queries import hash_password
from web.main import app


# ── Safety guard: refuse to run tests against non-test DB ─────────────────────

def assert_test_db(dsn: str | None = None) -> None:
    """
    Refuse to run if DATABASE_URL doesn't look like a test DB.
    A DSN is considered a test DB if either:
      - the database name contains 'test' (e.g. equipment_db_test), or
      - the env var PYTEST_ALLOW_PROD_DB=1 is set (explicit escape hatch).
    Raises SystemExit otherwise — destructive cleanups (DELETE FROM equipment ...)
    in tests must never touch production data.
    """
    if os.environ.get("PYTEST_ALLOW_PROD_DB") == "1":
        return
    dsn = dsn or settings.database_url
    # Extract the db name (last path segment before query string)
    db_name = dsn.rsplit("/", 1)[-1].split("?", 1)[0].lower()
    if "test" not in db_name:
        masked = dsn.rsplit("@", 1)[-1] if "@" in dsn else dsn
        raise SystemExit(
            f"REFUSING to run tests against non-test DB: ...{masked}\n"
            f"Set DATABASE_URL to a database whose name contains 'test' "
            f"(e.g. equipment_db_test) or set PYTEST_ALLOW_PROD_DB=1 to override."
        )


def _ensure_test_db_exists() -> None:
    """Create the test database via the 'postgres' maintenance DB if missing.
    Idempotent — safe to call every session."""
    sync_dsn = (
        settings.database_url
        .replace("postgresql+asyncpg://", "postgresql://")
        .replace("postgresql+psycopg2://", "postgresql://")
    )
    base, _, tail = sync_dsn.rpartition("/")
    target_db = tail.split("?", 1)[0]
    maintenance_dsn = f"{base}/postgres"
    conn = psycopg2.connect(maintenance_dsn)
    conn.autocommit = True  # CREATE DATABASE cannot run inside a transaction
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{target_db}"')
    finally:
        conn.close()


def _run_migrations() -> None:
    """Run `alembic upgrade head` against the configured (test) database."""
    from alembic.config import Config
    from alembic import command
    here = os.path.dirname(os.path.abspath(__file__))
    cfg = Config(os.path.join(here, "..", "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session", autouse=True)
def _setup_test_db():
    """Guard + create test DB if missing + run migrations — before any test."""
    assert_test_db()
    _ensure_test_db_exists()
    _run_migrations()
    yield

# ── Connection string for psycopg2 (sync, session-level setup) ───────────────
_PG_DSN = (
    settings.database_url
    .replace("postgresql+asyncpg://", "postgresql://")
    .replace("postgresql+psycopg2://", "postgresql://")
)

TEST_ADMIN_USER = "pytest_admin"
TEST_ADMIN_PASS = "PyTestAdmin999!"
TEST_PLAIN_USER = "pytest_user"
TEST_PLAIN_PASS = "PyTestUser999!"


def _sync_exec(sql: str, params: tuple = ()) -> None:
    conn = psycopg2.connect(_PG_DSN)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _sync_fetchone(sql: str, params: tuple = ()):
    conn = psycopg2.connect(_PG_DSN)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def _upsert_user(username: str, password: str, role: str) -> None:
    hashed = hash_password(password)
    _sync_exec(
        """
        INSERT INTO users (username, password, role, force_change_pw, is_active)
        VALUES (%s, %s, %s, false, true)
        ON CONFLICT (username) DO UPDATE
            SET password        = EXCLUDED.password,
                role            = EXCLUDED.role,
                force_change_pw = false,
                is_active       = true
        """,
        (username, hashed, role),
    )


@pytest.fixture(scope="session", autouse=True)
def create_test_users(_setup_test_db):
    """Create test admin + regular user once for the entire session.
    Depends on _setup_test_db to ensure migrations have run before inserting."""
    _upsert_user(TEST_ADMIN_USER, TEST_ADMIN_PASS, "admin")
    _upsert_user(TEST_PLAIN_USER, TEST_PLAIN_PASS, "user")
    yield
    _sync_exec(
        "DELETE FROM users WHERE username IN (%s, %s)",
        (TEST_ADMIN_USER, TEST_PLAIN_USER),
    )


# ── DB override — NullPool prevents event-loop cross-contamination ────────────

@pytest.fixture(autouse=True)
def override_get_db():
    """
    Override get_db with a NullPool engine so every request creates a fresh
    asyncpg connection bound to the current event loop.
    This is the standard fix for "Future attached to a different loop" in tests.
    """
    test_engine = create_async_engine(settings.database_url, poolclass=NullPool)
    TestSession = sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)

    async def _get_test_db():
        async with TestSession() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = _get_test_db
    yield
    app.dependency_overrides.pop(get_db, None)


# ── Client fixtures ───────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def anon_client() -> AsyncClient:
    """Unauthenticated client."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def admin_client(create_test_users, override_get_db) -> AsyncClient:
    """Client logged in as the test admin."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post("/api/auth/login",
                             json={"username": TEST_ADMIN_USER, "password": TEST_ADMIN_PASS})
        assert resp.status_code == 200, f"admin login failed: {resp.text}"
        yield ac


@pytest_asyncio.fixture
async def user_client(create_test_users, override_get_db) -> AsyncClient:
    """Client logged in as the test plain user (non-admin)."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.post("/api/auth/login",
                             json={"username": TEST_PLAIN_USER, "password": TEST_PLAIN_PASS})
        assert resp.status_code == 200, f"user login failed: {resp.text}"
        yield ac


# ── Equipment cleanup helper ──────────────────────────────────────────────────

def cleanup_equipment(registration_no: str) -> None:
    """Delete equipment by registration_no (sync, safe to call in finally)."""
    _sync_exec(
        "DELETE FROM equipment WHERE registration_no = %s",
        (registration_no,),
    )


def cleanup_user(username: str) -> None:
    """Hard-delete user by username (sync, ensures clean state between test runs)."""
    _sync_exec("DELETE FROM users WHERE username = %s", (username,))


# ── Audit-log helpers ─────────────────────────────────────────────────────────

def audit_count() -> int:
    """Return the current row count in audit_log (sync)."""
    return _sync_fetchone("SELECT COUNT(*) FROM audit_log")[0]


@pytest.fixture
def tmp_backup_dir(tmp_path, monkeypatch):
    """Per-test backup directory for reset_db snapshots so tests can inspect
    the .json.gz file without polluting /app/backups."""
    monkeypatch.setattr(settings, "reset_db_backup_dir", str(tmp_path))
    return tmp_path


def latest_audit() -> dict:
    """Return the most recent audit_log row as a dict (sync). Useful for
    tests that snapshot the count first, perform an action, then inspect
    only the new row's contents."""
    row = _sync_fetchone(
        "SELECT user_id, action, entity, entity_id, detail_json "
        "FROM audit_log ORDER BY id DESC LIMIT 1"
    )
    if row is None:
        return {}
    return {
        "user_id":     row[0],
        "action":      row[1],
        "entity":      row[2],
        "entity_id":   row[3],
        "detail_json": row[4],
    }
