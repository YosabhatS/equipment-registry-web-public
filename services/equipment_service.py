from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from web.database import queries as db
from web.database.models import equipment as equipment_table

PAGE_SIZE: int = 50

SORT_COLUMN_MAP: dict[str, str] = {
    "registration_no": "e.registration_no",
    "name":            "e.name",
    "brand":           "e.brand",
    "building":        "l.building",
    "quantity":        "e.quantity",
    "unit_price":      "e.unit_price",
    "fiscal_year":     "e.fiscal_year",
    "status_name":     "st.name",
}

_DEFAULT_ORDER_COL = "e.id"


class ValidationError(Exception):
    pass


@dataclass
class SearchResult:
    rows: list[dict]
    total: int
    total_pages: int
    page: int


def format_price(value) -> str:
    return f"{value:,.2f}" if value is not None else ""


def get_status_color(status_name: str | None) -> str | None:
    if not status_name:
        return None
    if "ชำรุด" in status_name:
        return "red"
    if "จำหน่าย" in status_name:
        return "gray"
    return None


async def validate_equipment(
    session: AsyncSession,
    regno: str,
    name: str,
    exclude_id: int | None = None,
) -> None:
    if not regno:
        raise ValidationError("กรุณากรอกเลขทะเบียน")
    if not name:
        raise ValidationError("กรุณากรอกชื่อครุภัณฑ์")
    if await db.registration_no_exists(session, regno, exclude_id=exclude_id):
        raise ValidationError(f"เลขทะเบียน '{regno}' มีอยู่แล้วในระบบ")


async def _resolve_location(session: AsyncSession, form_data: dict) -> dict:
    data = dict(form_data)
    building = data.pop("building", "") or ""
    if building.strip():
        data["current_location_id"] = await db.upsert_location(session, building)
    else:
        data["current_location_id"] = None
    return data


async def save_equipment(
    session: AsyncSession,
    form_data: dict,
    user_id: int | None = None,
) -> str:
    regno = (form_data.get("registration_no") or "").strip()
    name  = (form_data.get("name") or "").strip()
    await validate_equipment(session, regno, name)
    data = await _resolve_location(session, form_data)
    # Use ON CONFLICT DO NOTHING so a race between two concurrent creates
    # produces a clean ValidationError instead of a 500-causing IntegrityError.
    inserted = await db.insert_equipment_if_new(session, data)
    if not inserted:
        raise ValidationError(f"เลขทะเบียน '{regno}' มีอยู่แล้วในระบบ")
    # Write the initial location history row so newly-created equipment shows
    # up in the move-trail (matches update_equipment's location-change tracking).
    new_loc = data.get("current_location_id")
    if new_loc is not None:
        eq_row = await session.execute(
            select(equipment_table.c.id).where(equipment_table.c.registration_no == regno)
        )
        eq_id = eq_row.scalar_one()
        await db.add_location_history(
            session, eq_id, new_loc, user_id=user_id, note="สร้างครุภัณฑ์",
        )
    return name


async def update_equipment(
    session: AsyncSession,
    eq_id: int,
    form_data: dict,
    user_id: int | None = None,
) -> None:
    regno = (form_data.get("registration_no") or "").strip()
    name  = (form_data.get("name") or "").strip()
    await validate_equipment(session, regno, name, exclude_id=eq_id)

    existing = await db.get_equipment_by_id(session, eq_id)
    old_location_id = existing.get("current_location_id") if existing else None

    data = await _resolve_location(session, form_data)
    await db.update_equipment(session, eq_id, data)

    # Record any location change (including X -> None and None -> Y).
    new_location_id = data.get("current_location_id")
    if old_location_id != new_location_id:
        note = "ลบที่อยู่" if new_location_id is None else ""
        await db.add_location_history(
            session, eq_id, new_location_id, user_id=user_id, note=note,
        )


async def delete_equipment(session: AsyncSession, eq_id: int) -> None:
    await db.delete_equipment(session, eq_id)


async def search(
    session: AsyncSession,
    search_text: str = "",
    filters: dict | None = None,
    order_by: str | None = None,
    order_dir: str = "ASC",
    page: int = 0,
) -> SearchResult:
    filters = filters or {}
    order_col = SORT_COLUMN_MAP.get(order_by or "", _DEFAULT_ORDER_COL)

    total = await db.count_equipment(session, search_text, filters)
    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))

    rows = await db.search_equipment(
        session,
        search_text=search_text,
        filters=filters,
        order_by=order_col,
        order_dir=order_dir,
        limit=PAGE_SIZE,
        offset=page * PAGE_SIZE,
    )
    return SearchResult(rows=rows, total=total, total_pages=total_pages, page=page)
