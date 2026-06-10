"""
database/queries.py — async Data Access Layer (แทน SQLite database.py เดิม)

ใช้ SQLAlchemy Core + asyncpg แทน sqlite3
หมายเหตุสำคัญ: ใช้ ILIKE แทน LIKE เสมอ (PostgreSQL case-sensitive)
"""
import hashlib
import hmac
import os

import bcrypt
from sqlalchemy import select, func, text, delete
from sqlalchemy.ext.asyncio import AsyncSession

from web.database.models import (
    acquisition_method, audit_log, equipment, equipment_location_history,
    fund_type, location, reset_db_requests, status, users,
)

# ─── Password hashing ─────────────────────────────────────────────────────────

_PBKDF2_ITERS = 260_000


def hash_password(password: str) -> str:
    """Hash รหัสผ่านด้วย bcrypt (สำหรับ user ใหม่)"""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(stored: str, provided: str) -> bool:
    """รองรับทั้ง bcrypt (ใหม่) และ pbkdf2 (legacy จาก desktop app)"""
    if stored.startswith("pbkdf2:"):
        return _verify_pbkdf2(stored, provided)
    return bcrypt.checkpw(provided.encode(), stored.encode())


def _verify_pbkdf2(stored: str, provided: str) -> bool:
    try:
        _, algo, iters, salt_hex, hash_hex = stored.split(":")
        salt = bytes.fromhex(salt_hex)
        key = hashlib.pbkdf2_hmac(algo, provided.encode(), salt, int(iters))
        return hmac.compare_digest(key.hex(), hash_hex)
    except Exception:
        return False


# ─── Authentication ───────────────────────────────────────────────────────────

async def authenticate(db: AsyncSession, username: str, password: str) -> dict | None:
    """ตรวจสอบ credentials คืน user row ถ้า password ถูกต้อง (รวม inactive user), None ถ้า password ผิด
    ไม่กรอง is_active ที่นี่ — ให้ router จัดการเพื่อส่ง 403 พร้อม error message ที่ชัดเจน"""
    result = await db.execute(
        select(users).where(users.c.username == username)
    )
    user = result.mappings().fetchone()
    if user is None:
        return None
    if not verify_password(user["password"], password):
        return None
    # migrate pbkdf2 → bcrypt on successful login (active users only)
    if user["is_active"] and user["password"].startswith("pbkdf2:"):
        await db.execute(
            users.update().where(users.c.id == user["id"]).values(password=hash_password(password))
        )
    return dict(user)


async def change_password(db: AsyncSession, user_id: int, new_password: str) -> None:
    """Update password and bump pw_version so any JWT minted before this call is invalidated."""
    await db.execute(
        users.update()
        .where(users.c.id == user_id)
        .values(
            password=hash_password(new_password),
            force_change_pw=False,
            pw_version=users.c.pw_version + 1,
        )
    )


# ─── Lookup tables ────────────────────────────────────────────────────────────

async def get_lookup_values(db: AsyncSession) -> dict:
    acq = [dict(r) for r in (await db.execute(
        select(acquisition_method.c.id, acquisition_method.c.name).order_by(acquisition_method.c.id)
    )).mappings().all()]

    fund = [dict(r) for r in (await db.execute(
        select(fund_type.c.id, fund_type.c.name).order_by(fund_type.c.id)
    )).mappings().all()]

    stat = [dict(r) for r in (await db.execute(
        select(status.c.id, status.c.name).order_by(status.c.id)
    )).mappings().all()]

    locs = [dict(r) for r in (await db.execute(
        select(location.c.id, location.c.building).order_by(location.c.building)
    )).mappings().all()]

    years_result = await db.execute(
        select(equipment.c.fiscal_year)
        .where(equipment.c.fiscal_year != None)
        .distinct()
        .order_by(equipment.c.fiscal_year)
    )
    years = [r[0] for r in years_result.all()]

    return {
        "acquisition_methods": acq,
        "fund_types": fund,
        "statuses": stat,
        "locations": locs,
        "fiscal_years": years,
    }


# ─── Location upsert ──────────────────────────────────────────────────────────

async def upsert_location(db: AsyncSession, building: str) -> int:
    """หรือสร้าง location row — atomic ด้วย ON CONFLICT"""
    building = (building or "").strip()
    result = await db.execute(
        text(
            "INSERT INTO location (building) VALUES (:b) "
            "ON CONFLICT (building) DO UPDATE SET updated_at = now() "
            "RETURNING id"
        ),
        {"b": building},
    )
    return result.scalar_one()


async def upsert_lookup(db: AsyncSession, table_name: str, name: str) -> int:
    """หาหรือสร้าง row ใน lookup table — atomic ด้วย ON CONFLICT"""
    _allowed = {"acquisition_method", "fund_type", "status"}
    if table_name not in _allowed:
        raise ValueError(f"ไม่อนุญาตตาราง: {table_name}")
    name = (name or "").strip()
    if not name:
        raise ValueError("name ห้ามว่าง")
    result = await db.execute(
        text(
            f"INSERT INTO {table_name} (name) VALUES (:n) "
            f"ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name "
            f"RETURNING id"
        ),
        {"n": name},
    )
    return result.scalar_one()


# ─── Equipment search / count ─────────────────────────────────────────────────

_ALLOWED_ORDER = {
    "e.id", "e.registration_no", "e.name", "e.brand",
    "e.fiscal_year", "e.unit_price", "e.quantity",
    "st.name", "l.building",
}

_BASE_SELECT = """
    SELECT
        e.id, e.registration_no, e.name, e.description,
        e.brand, e.model, e.country_of_origin,
        e.quantity, e.unit, e.unit_price, e.fiscal_year,
        e.acquisition_method_id, e.fund_type_id,
        e.status_id, e.current_location_id,
        e.created_at, e.updated_at,
        am.name AS acquisition_method_name,
        ft.name AS fund_type_name,
        st.name AS status_name,
        l.building
    FROM equipment e
    LEFT JOIN acquisition_method am ON e.acquisition_method_id = am.id
    LEFT JOIN fund_type           ft ON e.fund_type_id           = ft.id
    LEFT JOIN status              st ON e.status_id              = st.id
    LEFT JOIN location            l  ON e.current_location_id    = l.id
"""

_COUNT_SELECT = """
    SELECT COUNT(*) FROM equipment e
    LEFT JOIN acquisition_method am ON e.acquisition_method_id = am.id
    LEFT JOIN fund_type           ft ON e.fund_type_id           = ft.id
    LEFT JOIN status              st ON e.status_id              = st.id
    LEFT JOIN location            l  ON e.current_location_id    = l.id
"""


def _escape_like(s: str) -> str:
    """Escape PostgreSQL ILIKE metacharacters so a user typing '50%' searches
    for the literal '50%' instead of 'starts with 50'."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _build_where(search_text: str, filters: dict) -> tuple[str, dict]:
    conditions = []
    params: dict = {}

    if search_text:
        # ILIKE (case-insensitive) + ESCAPE so literal % and _ work as expected.
        conditions.append(
            "(e.registration_no ILIKE :q ESCAPE '\\' "
            "OR e.name ILIKE :q ESCAPE '\\' "
            "OR e.brand ILIKE :q ESCAPE '\\' "
            "OR e.model ILIKE :q ESCAPE '\\')"
        )
        params["q"] = f"%{_escape_like(search_text)}%"

    filter_map = {
        "fiscal_year":           "e.fiscal_year = :fiscal_year",
        "status_id":             "e.status_id = :status_id",
        "acquisition_method_id": "e.acquisition_method_id = :acquisition_method_id",
        "fund_type_id":          "e.fund_type_id = :fund_type_id",
        "location_id":           "e.current_location_id = :location_id",
    }
    for key, clause in filter_map.items():
        if filters.get(key):
            conditions.append(clause)
            params[key] = filters[key]

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    return where, params


async def count_equipment(db: AsyncSession, search_text: str = "", filters: dict = None) -> int:
    filters = filters or {}
    where, params = _build_where(search_text, filters)
    result = await db.execute(text(f"{_COUNT_SELECT} {where}"), params)
    return result.scalar_one()


async def search_equipment(
    db: AsyncSession,
    search_text: str = "",
    filters: dict = None,
    order_by: str = "e.id",
    order_dir: str = "ASC",
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    filters = filters or {}
    # Clamp to a positive range so a future caller passing user input directly
    # (e.g. a -1 from a typo'd CLI script) cannot crash Postgres with
    # "LIMIT/OFFSET must not be negative". Routers currently gate with
    # Query(ge=0), but defence-in-depth here is cheap.
    limit = max(1, min(int(limit), 500))
    offset = max(0, int(offset))
    where, params = _build_where(search_text, filters)

    if order_by not in _ALLOWED_ORDER:
        order_by = "e.id"
    order_dir = "DESC" if order_dir.upper() == "DESC" else "ASC"

    params["limit"] = limit
    params["offset"] = offset

    sql = f"{_BASE_SELECT} {where} ORDER BY {order_by} {order_dir} LIMIT :limit OFFSET :offset"
    result = await db.execute(text(sql), params)
    return [dict(r) for r in result.mappings().all()]


# ─── Equipment CRUD ───────────────────────────────────────────────────────────

async def get_equipment_by_id(db: AsyncSession, eq_id: int) -> dict | None:
    result = await db.execute(
        text(f"{_BASE_SELECT} WHERE e.id = :id"),
        {"id": eq_id},
    )
    row = result.mappings().fetchone()
    return dict(row) if row else None


async def registration_no_exists(db: AsyncSession, reg_no: str, exclude_id: int = None) -> bool:
    q = select(equipment.c.id).where(equipment.c.registration_no == reg_no)
    if exclude_id is not None:
        q = q.where(equipment.c.id != exclude_id)
    result = await db.execute(q)
    return result.fetchone() is not None


async def insert_equipment(db: AsyncSession, data: dict) -> int:
    result = await db.execute(
        equipment.insert().values(
            registration_no=data.get("registration_no"),
            name=data.get("name"),
            description=data.get("description"),
            brand=data.get("brand"),
            model=data.get("model"),
            country_of_origin=data.get("country_of_origin"),
            quantity=data.get("quantity", 1),
            unit=data.get("unit"),
            unit_price=data.get("unit_price"),
            fiscal_year=data.get("fiscal_year"),
            acquisition_method_id=data.get("acquisition_method_id"),
            fund_type_id=data.get("fund_type_id"),
            status_id=data.get("status_id"),
            current_location_id=data.get("current_location_id"),
        )
    )
    return result.inserted_primary_key[0]


async def update_equipment(db: AsyncSession, eq_id: int, data: dict) -> None:
    await db.execute(
        equipment.update().where(equipment.c.id == eq_id).values(
            registration_no=data.get("registration_no"),
            name=data.get("name"),
            description=data.get("description"),
            brand=data.get("brand"),
            model=data.get("model"),
            country_of_origin=data.get("country_of_origin"),
            quantity=data.get("quantity", 1),
            unit=data.get("unit"),
            unit_price=data.get("unit_price"),
            fiscal_year=data.get("fiscal_year"),
            acquisition_method_id=data.get("acquisition_method_id"),
            fund_type_id=data.get("fund_type_id"),
            status_id=data.get("status_id"),
            current_location_id=data.get("current_location_id"),
            updated_at=func.now(),
        )
    )


async def delete_equipment(db: AsyncSession, eq_id: int) -> None:
    await db.execute(equipment.delete().where(equipment.c.id == eq_id))


async def insert_equipment_if_new(db: AsyncSession, data: dict) -> bool:
    """Insert equipment only if registration_no does not exist (ON CONFLICT DO NOTHING).
    Returns True if inserted, False if duplicate."""
    result = await db.execute(
        text("""
            INSERT INTO equipment
                (registration_no, name, description, brand, model, country_of_origin,
                 quantity, unit, unit_price, fiscal_year,
                 acquisition_method_id, fund_type_id, status_id, current_location_id)
            VALUES
                (:registration_no, :name, :description, :brand, :model, :country_of_origin,
                 :quantity, :unit, :unit_price, :fiscal_year,
                 :acquisition_method_id, :fund_type_id, :status_id, :current_location_id)
            ON CONFLICT (registration_no) DO NOTHING
            RETURNING id
        """),
        {
            "registration_no":       data.get("registration_no"),
            "name":                  data.get("name"),
            "description":           data.get("description"),
            "brand":                 data.get("brand"),
            "model":                 data.get("model"),
            "country_of_origin":     data.get("country_of_origin"),
            "quantity":              data.get("quantity", 1),
            "unit":                  data.get("unit"),
            "unit_price":            data.get("unit_price"),
            "fiscal_year":           data.get("fiscal_year"),
            "acquisition_method_id": data.get("acquisition_method_id"),
            "fund_type_id":          data.get("fund_type_id"),
            "status_id":             data.get("status_id"),
            "current_location_id":   data.get("current_location_id"),
        },
    )
    return result.fetchone() is not None


# ─── Location history ─────────────────────────────────────────────────────────

async def get_location_history(db: AsyncSession, equipment_id: int) -> list[dict]:
    # LEFT JOIN because location_id may be NULL (a "location cleared" event).
    result = await db.execute(
        text("""
            SELECT h.id, h.equipment_id, h.location_id, l.building,
                   h.user_id, u.username AS user_username,
                   h.moved_at::text AS moved_at, h.note, h.created_at
            FROM equipment_location_history h
            LEFT JOIN location l ON h.location_id = l.id
            LEFT JOIN users    u ON h.user_id     = u.id
            WHERE h.equipment_id = :eid
            ORDER BY h.moved_at DESC, h.id DESC
        """),
        {"eid": equipment_id},
    )
    return [dict(r) for r in result.mappings().all()]


async def add_location_history(
    db: AsyncSession,
    equipment_id: int,
    location_id: int | None,
    user_id: int | None = None,
    note: str = "",
) -> None:
    await db.execute(
        equipment_location_history.insert().values(
            equipment_id=equipment_id,
            location_id=location_id,
            user_id=user_id,
            note=note,
        )
    )


# ─── Export ───────────────────────────────────────────────────────────────────

async def export_equipment(
    db: AsyncSession,
    search_text: str = "",
    filters: dict = None,
    limit: int | None = None,
) -> list[dict]:
    filters = filters or {}
    where, params = _build_where(search_text, filters)
    sql = f"{_BASE_SELECT} {where} ORDER BY e.fiscal_year, e.registration_no"
    if limit is not None:
        sql += " LIMIT :_limit"
        params["_limit"] = int(limit)
    result = await db.execute(text(sql), params)
    return [dict(r) for r in result.mappings().all()]


# ─── Audit log ───────────────────────────────────────────────────────────────

async def write_audit_log(
    db: AsyncSession,
    user_id: int | None,
    action: str,
    entity: str | None = None,
    entity_id: int | None = None,
    detail: dict | None = None,
) -> None:
    import json
    await db.execute(
        audit_log.insert().values(
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=entity_id,
            detail_json=json.dumps(detail, ensure_ascii=False, default=str) if detail else None,
        )
    )


# ─── Audit log search / count / purge ─────────────────────────────────────────

def _parse_iso_date(s: str | None):
    """Convert 'YYYY-MM-DD' → date object (asyncpg refuses bare strings)."""
    if not s:
        return None
    from datetime import date
    return date.fromisoformat(s)


def _build_audit_where(
    user_id: int | None,
    action: str | None,
    entity: str | None,
    entity_id: int | None,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, dict]:
    """Compose the WHERE fragment + bound params for audit_log queries."""
    conditions: list[str] = []
    params: dict = {}
    if user_id is not None:
        conditions.append("a.user_id = :user_id")
        params["user_id"] = user_id
    if action:
        conditions.append("a.action = :action")
        params["action"] = action
    if entity:
        conditions.append("a.entity = :entity")
        params["entity"] = entity
    if entity_id is not None:
        conditions.append("a.entity_id = :entity_id")
        params["entity_id"] = entity_id
    start_dt = _parse_iso_date(start_date)
    end_dt = _parse_iso_date(end_date)
    if start_dt:
        conditions.append("a.created_at >= :start_date")
        params["start_date"] = start_dt
    if end_dt:
        # end_date is exclusive at +1 day so a user picking "2026-05-17" still
        # gets every event from that day regardless of time-of-day.
        from datetime import timedelta
        conditions.append("a.created_at < :end_date_exclusive")
        params["end_date_exclusive"] = end_dt + timedelta(days=1)
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    return where, params


_AUDIT_BASE_SELECT = """
    SELECT a.id, a.user_id, u.username AS user_username,
           a.action, a.entity, a.entity_id, a.detail_json,
           a.created_at
    FROM audit_log a
    LEFT JOIN users u ON a.user_id = u.id
"""

_AUDIT_COUNT_SELECT = "SELECT COUNT(*) FROM audit_log a"


async def count_audit_logs(
    db: AsyncSession,
    user_id: int | None = None,
    action: str | None = None,
    entity: str | None = None,
    entity_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> int:
    where, params = _build_audit_where(user_id, action, entity, entity_id, start_date, end_date)
    result = await db.execute(text(f"{_AUDIT_COUNT_SELECT} {where}"), params)
    return result.scalar_one()


async def get_audit_logs(
    db: AsyncSession,
    user_id: int | None = None,
    action: str | None = None,
    entity: str | None = None,
    entity_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    order_dir: str = "DESC",
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    where, params = _build_audit_where(user_id, action, entity, entity_id, start_date, end_date)
    order_dir = "ASC" if order_dir.upper() == "ASC" else "DESC"
    params["_limit"] = min(int(limit), 200)
    params["_offset"] = max(int(offset), 0)
    sql = (
        f"{_AUDIT_BASE_SELECT} {where} "
        f"ORDER BY a.id {order_dir} "
        f"LIMIT :_limit OFFSET :_offset"
    )
    result = await db.execute(text(sql), params)
    return [dict(r) for r in result.mappings().all()]


async def purge_audit_logs(db: AsyncSession, older_than_days: int) -> int:
    """Delete rows older than the given threshold; return number deleted."""
    result = await db.execute(
        text(
            "DELETE FROM audit_log "
            "WHERE created_at < NOW() - make_interval(days => :d)"
        ),
        {"d": int(older_than_days)},
    )
    return result.rowcount or 0


# ─── Reset database ───────────────────────────────────────────────────────────

async def reset_database(db: AsyncSession) -> dict:
    count_result = await db.execute(text("SELECT COUNT(*) FROM equipment"))
    deleted = count_result.scalar_one()
    await db.execute(text("DELETE FROM equipment_location_history"))
    await db.execute(text("DELETE FROM equipment"))
    # Audit rows that reference equipment ids become dangling after the
    # sequence restart below — purge them so a brand-new equipment with id=1
    # doesn't inherit history from the old equipment that used to hold that id.
    # login/logout/user/reset_db audits use other entity values and are kept.
    await db.execute(text("DELETE FROM audit_log WHERE entity = 'equipment'"))
    # reset sequences
    await db.execute(text("ALTER SEQUENCE equipment_id_seq RESTART WITH 1"))
    await db.execute(text("ALTER SEQUENCE equipment_location_history_id_seq RESTART WITH 1"))
    return {"deleted": deleted}


# ─── Reset-database request lifecycle (two-step confirm flow) ─────────────────

async def create_reset_db_request(
    db: AsyncSession,
    *,
    admin_id: int,
    token_hash: str,
    reason: str,
    client_ip: str | None,
    user_agent: str | None,
    not_before_at,
    expires_at,
) -> int:
    """Insert a new pending reset request. Returns the row id."""
    result = await db.execute(
        reset_db_requests.insert().values(
            admin_user_id=admin_id,
            token_hash=token_hash,
            reason=reason,
            client_ip=client_ip,
            user_agent=user_agent,
            not_before_at=not_before_at,
            expires_at=expires_at,
            status="pending",
        ).returning(reset_db_requests.c.id)
    )
    return result.scalar_one()


async def get_reset_db_request_by_token(db: AsyncSession, token_hash: str) -> dict | None:
    """Lookup a pending request by token hash. Uses SELECT ... FOR UPDATE so
    concurrent executes on the same token serialize and only one wins."""
    result = await db.execute(
        text(
            "SELECT id, admin_user_id, token_hash, reason, client_ip, user_agent, "
            "       requested_at, not_before_at, expires_at, status, "
            "       executed_at, snapshot_path, before_count, cancel_reason "
            "FROM reset_db_requests WHERE token_hash = :h FOR UPDATE"
        ),
        {"h": token_hash},
    )
    row = result.mappings().fetchone()
    return dict(row) if row else None


async def mark_reset_db_request_executed(
    db: AsyncSession, request_id: int, snapshot_path: str, before_count: int
) -> None:
    await db.execute(
        reset_db_requests.update()
        .where(reset_db_requests.c.id == request_id)
        .values(
            status="executed",
            executed_at=func.now(),
            snapshot_path=snapshot_path,
            before_count=before_count,
        )
    )


async def mark_reset_db_request_cancelled(
    db: AsyncSession, request_id: int, cancel_reason: str
) -> None:
    # Conditional UPDATE — only flip a still-pending row. Preserves the
    # 'executed' status (and its snapshot_path / before_count metadata) when a
    # replay attempt hits, and preserves the original cancel_reason when a
    # second guard fails on an already-cancelled row.
    await db.execute(
        reset_db_requests.update()
        .where(
            (reset_db_requests.c.id == request_id)
            & (reset_db_requests.c.status == "pending")
        )
        .values(status="cancelled", cancel_reason=cancel_reason)
    )


async def dump_equipment_snapshot(db: AsyncSession) -> dict:
    """Return a fully-serializable dump of equipment + history for backup before reset."""
    from datetime import datetime, timezone
    eq_rows = (await db.execute(select(equipment))).mappings().all()
    hist_rows = (await db.execute(select(equipment_location_history))).mappings().all()
    return {
        "dumped_at": datetime.now(timezone.utc).isoformat(),
        "equipment": [dict(r) for r in eq_rows],
        "equipment_location_history": [dict(r) for r in hist_rows],
    }
