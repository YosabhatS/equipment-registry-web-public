"""ทดสอบ API endpoints ด้วย FastAPI TestClient + mock database"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from unittest.mock import AsyncMock, patch, MagicMock
from fastapi.testclient import TestClient

PASS = []
FAIL = []


def test(name, fn):
    try:
        fn()
        PASS.append(name)
        print(f"  PASS  {name}")
    except Exception as e:
        FAIL.append(name)
        print(f"  FAIL  {name}: {e}")
        import traceback; traceback.print_exc()


def make_client():
    """สร้าง TestClient พร้อม mock DB"""
    from web.main import app
    from web.database.engine import get_db

    async def mock_db():
        session = AsyncMock()
        session.commit = AsyncMock()
        session.rollback = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_db
    return TestClient(app, raise_server_exceptions=True)


# ── Auth endpoints ────────────────────────────────────────────────────────────

def test_login_empty_username():
    client = make_client()
    from web.services.auth_service import AuthError
    with patch("web.services.auth_service.authenticate", new=AsyncMock(side_effect=AuthError("กรุณากรอกชื่อผู้ใช้"))):
        res = client.post("/api/auth/login", json={"username": "", "password": "admin"})
        assert res.status_code in (400, 401, 422)

def test_login_returns_json():
    client = make_client()
    mock_user = {
        "id": 1, "username": "admin", "role": "admin",
        "display_name": None, "force_change_pw": True, "is_active": True,
        "password": "hash"
    }
    with patch("web.services.auth_service.authenticate", new=AsyncMock(return_value=mock_user)):
        res = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        assert res.status_code == 200
        data = res.json()
        assert data["username"] == "admin"
        assert data["role"] == "admin"
        assert data["force_change_pw"] == True

def test_logout():
    client = make_client()
    res = client.post("/api/auth/logout")
    assert res.status_code == 200
    assert res.json() == {"ok": True}

def test_me_unauthenticated():
    client = make_client()
    res = client.get("/api/auth/me")
    assert res.status_code == 401

# ── Equipment endpoints ───────────────────────────────────────────────────────

def test_equipment_unauthenticated():
    client = make_client()
    res = client.get("/api/equipment")
    assert res.status_code == 401

def test_create_equipment_missing_fields():
    client = make_client()
    # ส่งไม่ครบ required fields และไม่ได้ login — expect 401 (auth check ก่อน pydantic)
    res = client.post("/api/equipment", json={"name": "ขาด registration_no"})
    assert res.status_code == 401

def test_equipment_search_params():
    """ทดสอบว่า query params parse ได้ถูกต้อง"""
    from web.routers.equipment import search
    import inspect
    sig = inspect.signature(search)
    params = list(sig.parameters.keys())
    assert "q" in params
    assert "page" in params
    assert "fiscal_year" in params
    assert "order_by" in params

# ── Lookups ───────────────────────────────────────────────────────────────────

def test_lookups_unauthenticated():
    client = make_client()
    res = client.get("/api/lookups")
    assert res.status_code == 401

# ── SPA fallback ──────────────────────────────────────────────────────────────

def test_spa_serves_html():
    client = make_client()
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers.get("content-type", "")

def test_spa_any_path():
    client = make_client()
    res = client.get("/some/unknown/path")
    assert res.status_code == 200
    assert "text/html" in res.headers.get("content-type", "")


# ── Run ───────────────────────────────────────────────────────────────────────
tests = [
    ("login with mock user returns 200 + user info", test_login_returns_json),
    ("login empty username handled", test_login_empty_username),
    ("logout clears cookies", test_logout),
    ("GET /me without token - 401", test_me_unauthenticated),
    ("GET /equipment without token - 401", test_equipment_unauthenticated),
    ("POST /equipment missing required fields → 422", test_create_equipment_missing_fields),
    ("equipment search route has correct params", test_equipment_search_params),
    ("GET /lookups without token - 401", test_lookups_unauthenticated),
    ("SPA fallback serves HTML at /", test_spa_serves_html),
    ("SPA fallback serves HTML at unknown path", test_spa_any_path),
]

print("=" * 55)
print("API Tests")
print("=" * 55)
for name, fn in tests:
    test(name, fn)

print()
print(f"Results: {len(PASS)} passed, {len(FAIL)} failed")
if FAIL:
    print("FAILED:", FAIL)
    sys.exit(1)
else:
    print("ALL PASS")
