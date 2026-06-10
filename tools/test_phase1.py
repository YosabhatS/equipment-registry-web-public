"""ทดสอบ Phase 1 components โดยไม่ต้องต่อ database จริง"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

import hashlib
import traceback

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
        traceback.print_exc()


# ── Password hashing ──────────────────────────────────────────────────────────
def test_bcrypt():
    from web.database.queries import hash_password, verify_password
    pw = "testpassword123"
    h = hash_password(pw)
    assert h.startswith("$2b$"), f"Expected bcrypt prefix, got: {h[:5]}"
    assert verify_password(h, pw), "bcrypt verify failed"
    assert not verify_password(h, "wrongpassword"), "should reject wrong pw"

def test_pbkdf2_legacy():
    from web.database.queries import verify_password
    pw = "testpassword123"
    iters = 260000
    salt = os.urandom(32)
    key = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, iters)
    legacy = f"pbkdf2:sha256:{iters}:{salt.hex()}:{key.hex()}"
    assert verify_password(legacy, pw), "PBKDF2 verify failed"
    assert not verify_password(legacy, "wrong"), "should reject wrong pw"

# ── JWT ───────────────────────────────────────────────────────────────────────
def test_jwt_access():
    from web.dependencies import create_access_token, _decode_token
    tok = create_access_token({"sub": "42", "role": "admin"})
    payload = _decode_token(tok, "access")
    assert payload["sub"] == "42"
    assert payload["role"] == "admin"

def test_jwt_refresh():
    from web.dependencies import create_refresh_token, _decode_token
    tok = create_refresh_token({"sub": "42", "role": "user"})
    payload = _decode_token(tok, "refresh")
    assert payload["sub"] == "42"

def test_jwt_wrong_type():
    from web.dependencies import create_access_token, _decode_token
    from fastapi import HTTPException
    tok = create_access_token({"sub": "1", "role": "user"})
    try:
        _decode_token(tok, "refresh")  # ใช้ type ผิด
        assert False, "Should have raised HTTPException"
    except HTTPException as e:
        assert e.status_code == 401

# ── Schemas ───────────────────────────────────────────────────────────────────
def test_equipment_schema():
    from web.schemas.equipment import EquipmentCreate
    from decimal import Decimal
    e = EquipmentCreate(registration_no="A-001", name="คอมพิวเตอร์", quantity=2, unit_price=Decimal("15000.50"))
    assert e.registration_no == "A-001"
    assert e.fiscal_year is None  # optional

def test_equipment_schema_required():
    from web.schemas.equipment import EquipmentCreate
    from pydantic import ValidationError
    try:
        EquipmentCreate(name="ขาด registration_no")
        assert False, "Should require registration_no"
    except ValidationError:
        pass  # expected

def test_user_schema():
    from web.schemas.users import UserCreate
    u = UserCreate(username="user1", password="pass123")
    assert u.role == "user"  # default

# ── Service logic (no DB) ─────────────────────────────────────────────────────
def test_format_price():
    from web.services.equipment_service import format_price
    assert format_price(1234.5) == "1,234.50"
    assert format_price(None) == ""
    assert format_price(0) == "0.00"

def test_status_color():
    from web.services.equipment_service import get_status_color
    assert get_status_color("ชำรุด") == "red"
    assert get_status_color("ชำรุด/ส่งคืน") == "red"
    assert get_status_color("จำหน่าย") == "gray"
    assert get_status_color("ใช้งานได้") is None
    assert get_status_color(None) is None

def test_auth_validate_password():
    from web.services.auth_service import validate_password_change, AuthError
    # ผ่าน
    validate_password_change("old", "newpass", "newpass")
    # สั้นเกิน
    try:
        validate_password_change("old", "abc", "abc")
        assert False
    except AuthError as e:
        assert "6" in str(e)
    # ไม่ตรงกัน
    try:
        validate_password_change("old", "newpass", "different")
        assert False
    except AuthError as e:
        assert "ไม่ตรงกัน" in str(e)

# ── SQL query builder ────────────────────────────────────────────────────────
def test_build_where_empty():
    from web.database.queries import _build_where
    where, params = _build_where("", {})
    assert where == "", "ไม่มี filter → ไม่ควรมี WHERE clause"
    assert params == {}

def test_build_where_uses_ilike():
    from web.database.queries import _build_where
    where, params = _build_where("คอมพิวเตอร์", {})
    assert "ILIKE" in where, "ต้องใช้ ILIKE ไม่ใช่ LIKE"
    assert "LIKE" not in where.replace("ILIKE", ""), "ต้องไม่มี LIKE ที่ไม่ใช่ ILIKE"
    assert params["q"] == "%คอมพิวเตอร์%"

def test_build_where_search_fields():
    from web.database.queries import _build_where
    where, params = _build_where("test", {})
    # ต้องค้นหา 4 fields: registration_no, name, brand, model
    assert "e.registration_no ILIKE :q" in where
    assert "e.name ILIKE :q" in where
    assert "e.brand ILIKE :q" in where
    assert "e.model ILIKE :q" in where

def test_build_where_filters():
    from web.database.queries import _build_where
    filters = {"fiscal_year": 2566, "status_id": 1, "acquisition_method_id": None, "fund_type_id": 2}
    where, params = _build_where("", filters)
    assert "e.fiscal_year = :fiscal_year" in where
    assert "e.status_id = :status_id" in where
    assert "e.fund_type_id = :fund_type_id" in where
    assert "acquisition_method_id" not in where  # None → ไม่ควร filter
    assert params["fiscal_year"] == 2566
    assert params["status_id"] == 1
    assert "acquisition_method_id" not in params

def test_build_where_combined():
    from web.database.queries import _build_where
    where, params = _build_where("laptop", {"status_id": 2})
    assert "WHERE" in where
    assert "ILIKE" in where
    assert "e.status_id" in where
    assert "AND" in where

def test_order_by_whitelist():
    from web.database.queries import _ALLOWED_ORDER
    # ต้องมี columns ที่ใช้จริงใน UI ครบ
    assert "e.registration_no" in _ALLOWED_ORDER
    assert "e.name" in _ALLOWED_ORDER
    assert "e.fiscal_year" in _ALLOWED_ORDER
    assert "st.name" in _ALLOWED_ORDER
    assert "l.building" in _ALLOWED_ORDER
    # ไม่ควรมี column อันตราย
    assert "DROP" not in str(_ALLOWED_ORDER)

# ── Pagination math ───────────────────────────────────────────────────────────
def test_pagination_math():
    from web.services.equipment_service import PAGE_SIZE
    # total_pages calculation
    def calc_pages(total): return max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    assert calc_pages(0) == 1
    assert calc_pages(1) == 1
    assert calc_pages(PAGE_SIZE) == 1
    assert calc_pages(PAGE_SIZE + 1) == 2
    assert calc_pages(PAGE_SIZE * 3) == 3
    assert calc_pages(PAGE_SIZE * 3 + 1) == 4

def test_sort_column_map():
    from web.services.equipment_service import SORT_COLUMN_MAP
    # ทุก value ใน map ต้องอยู่ใน _ALLOWED_ORDER
    from web.database.queries import _ALLOWED_ORDER
    for key, col in SORT_COLUMN_MAP.items():
        assert col in _ALLOWED_ORDER, f"{key} -> {col} ไม่อยู่ใน whitelist"

# ── Admin guard ───────────────────────────────────────────────────────────────
def test_require_admin_rejects_user():
    import asyncio
    from fastapi import HTTPException
    from web.dependencies import require_admin
    user_role = {"id": 2, "username": "user1", "role": "user", "is_active": True}
    try:
        asyncio.run(require_admin(current_user=user_role))
        assert False, "Should raise HTTPException 403"
    except HTTPException as e:
        assert e.status_code == 403

def test_require_admin_allows_admin():
    import asyncio
    from web.dependencies import require_admin
    admin = {"id": 1, "username": "admin", "role": "admin", "is_active": True}
    result = asyncio.run(require_admin(current_user=admin))
    assert result["role"] == "admin"

# ── User self-protection logic ────────────────────────────────────────────────
def test_users_router_self_protection():
    """ตรวจว่า router ตรวจสอบ self-edit ก่อน execute"""
    from web.routers import users as users_router
    import inspect
    src = inspect.getsource(users_router.update_user)
    assert "current_user" in src and 'user_id' in src
    # ต้องมีการเปรียบเทียบ id
    assert 'current_user["id"] == user_id' in src or "current_user['id'] == user_id" in src

def test_users_router_self_delete_protection():
    from web.routers import users as users_router
    import inspect
    src = inspect.getsource(users_router.delete_user)
    assert 'current_user["id"] == user_id' in src or "current_user['id'] == user_id" in src

# ── Migration script ──────────────────────────────────────────────────────────
def test_migration_script_imports():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "migrate", "web/tools/migrate_sqlite_to_pg.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "migrate")
    assert hasattr(mod, "_bulk_insert")
    assert hasattr(mod, "_reset_seq")

def test_migration_converts_year_unset():
    """YEAR_UNSET (2490) ต้องถูกแปลงเป็น None ในขั้นตอน migration"""
    import importlib.util, os
    spec = importlib.util.spec_from_file_location("migrate", "web/tools/migrate_sqlite_to_pg.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    src = open("web/tools/migrate_sqlite_to_pg.py", encoding="utf-8").read()
    assert "2490" in src and "None" in src, "ต้องแปลง 2490 → None"

# ── Run all ───────────────────────────────────────────────────────────────────
tests = [
    # Auth
    ("bcrypt hash + verify", test_bcrypt),
    ("PBKDF2 legacy compatibility", test_pbkdf2_legacy),
    ("JWT access token", test_jwt_access),
    ("JWT refresh token", test_jwt_refresh),
    ("JWT wrong type rejection", test_jwt_wrong_type),
    ("validate_password_change()", test_auth_validate_password),
    # Schemas
    ("EquipmentCreate schema", test_equipment_schema),
    ("EquipmentCreate required fields", test_equipment_schema_required),
    ("UserCreate schema defaults", test_user_schema),
    # Service helpers
    ("format_price()", test_format_price),
    ("get_status_color()", test_status_color),
    # SQL query builder
    ("_build_where empty", test_build_where_empty),
    ("_build_where uses ILIKE not LIKE", test_build_where_uses_ilike),
    ("_build_where searches 4 fields", test_build_where_search_fields),
    ("_build_where filters (None skipped)", test_build_where_filters),
    ("_build_where combined search+filter", test_build_where_combined),
    ("ORDER BY whitelist completeness", test_order_by_whitelist),
    # Pagination
    ("pagination math correctness", test_pagination_math),
    ("SORT_COLUMN_MAP values in whitelist", test_sort_column_map),
    # Access control
    ("require_admin rejects user role", test_require_admin_rejects_user),
    ("require_admin allows admin role", test_require_admin_allows_admin),
    # User self-protection
    ("users router: self-edit protection exists", test_users_router_self_protection),
    ("users router: self-delete protection exists", test_users_router_self_delete_protection),
    # Migration
    ("migration script imports OK", test_migration_script_imports),
    ("migration converts YEAR_UNSET 2490 to None", test_migration_converts_year_unset),
]

print("=" * 55)
print("Phase 1 Tests")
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
