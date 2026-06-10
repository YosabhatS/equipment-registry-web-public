"""
routers/audit.py — admin-only audit-log API.

  GET    /api/admin/audit-log         paginated list + filters
  POST   /api/admin/audit-log/purge   admin retention (confirm + min 30d)
  GET    /api/admin/audit-log/export  CSV (Thai filename, capped at export_max_rows)

All endpoints require admin. detail_json (TEXT) is parsed to dict before
leaving the API so the SPA receives objects directly.
"""

import csv
import io
import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from web.lib.excel_exporter import safe_cell

from web.config import settings
from web.database import queries as db_queries
from web.database.engine import get_db
from web.dependencies import require_admin
from web.routers.import_export import _content_disposition
from web.schemas.audit import AuditLogRow, AuditPurgeRequest, AuditSearchResult

router = APIRouter()
logger = logging.getLogger(__name__)


def _parse_detail(detail_json: str | None) -> dict | None:
    """Safely parse the TEXT detail_json column into a dict for the response."""
    if not detail_json:
        return None
    try:
        parsed = json.loads(detail_json)
    except (json.JSONDecodeError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _row_to_model(row: dict) -> AuditLogRow:
    created = row["created_at"]
    if isinstance(created, datetime):
        created_str = created.isoformat()
    else:
        created_str = str(created)
    return AuditLogRow(
        id=row["id"],
        user_id=row.get("user_id"),
        user_username=row.get("user_username"),
        action=row["action"],
        entity=row.get("entity"),
        entity_id=row.get("entity_id"),
        detail=_parse_detail(row.get("detail_json")),
        created_at=created_str,
    )


# ── List ──────────────────────────────────────────────────────────────────────

def _validate_date_filters(start_date: str | None, end_date: str | None) -> None:
    """Reject malformed YYYY-MM-DD strings with 400 before they reach asyncpg
    where date.fromisoformat() would raise an uncaught ValueError → 500."""
    from datetime import date
    for label, value in (("start_date", start_date), ("end_date", end_date)):
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise HTTPException(400, f"{label} ต้องเป็นรูปแบบ YYYY-MM-DD")


@router.get("/audit-log", response_model=AuditSearchResult)
async def list_audit_logs(
    page: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    user_id: int | None = Query(None, gt=0),
    action: str | None = Query(None, max_length=50),
    entity: str | None = Query(None, max_length=50),
    entity_id: int | None = Query(None, gt=0),
    start_date: str | None = Query(None, max_length=10),  # YYYY-MM-DD
    end_date: str | None = Query(None, max_length=10),
    order_dir: str = Query("DESC", pattern="^(?i)(asc|desc)$"),
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    _validate_date_filters(start_date, end_date)
    total = await db_queries.count_audit_logs(
        db, user_id, action, entity, entity_id, start_date, end_date,
    )
    total_pages = max(1, (total + limit - 1) // limit)
    page = max(0, min(page, total_pages - 1))
    rows = await db_queries.get_audit_logs(
        db, user_id=user_id, action=action, entity=entity, entity_id=entity_id,
        start_date=start_date, end_date=end_date,
        order_dir=order_dir, limit=limit, offset=page * limit,
    )
    return AuditSearchResult(
        rows=[_row_to_model(r) for r in rows],
        total=total,
        total_pages=total_pages,
        page=page,
    )


# ── Purge ─────────────────────────────────────────────────────────────────────

@router.post("/audit-log/purge")
async def purge_audit_logs(
    body: AuditPurgeRequest,
    current_admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if body.confirm_word != "ยืนยัน":
        raise HTTPException(400, "กรุณากรอก 'ยืนยัน' เพื่อยืนยันการล้าง log")
    deleted = await db_queries.purge_audit_logs(db, body.older_than_days)
    try:
        await db_queries.write_audit_log(
            db, current_admin["id"], "audit_purge",
            detail={"older_than_days": body.older_than_days, "deleted": deleted},
        )
    except Exception:
        logger.error("Failed to write audit log for audit_purge", exc_info=True)
    return {"deleted": deleted}


# ── CSV export ────────────────────────────────────────────────────────────────

_CSV_COLUMNS = [
    "id", "created_at", "user_id", "user_username",
    "action", "entity", "entity_id", "detail",
]


@router.get("/audit-log/export")
async def export_audit_logs(
    user_id: int | None = Query(None, gt=0),
    action: str | None = Query(None, max_length=50),
    entity: str | None = Query(None, max_length=50),
    entity_id: int | None = Query(None, gt=0),
    start_date: str | None = Query(None, max_length=10),
    end_date: str | None = Query(None, max_length=10),
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    _validate_date_filters(start_date, end_date)
    total = await db_queries.count_audit_logs(
        db, user_id, action, entity, entity_id, start_date, end_date,
    )
    if total > settings.export_max_rows:
        raise HTTPException(
            413,
            f"ผลลัพธ์มากเกิน ({total:,} แถว, สูงสุด {settings.export_max_rows:,}). "
            f"กรุณากรองให้แคบลงก่อน export",
        )
    rows = await db_queries.get_audit_logs(
        db, user_id=user_id, action=action, entity=entity, entity_id=entity_id,
        start_date=start_date, end_date=end_date,
        order_dir="DESC", limit=settings.export_max_rows, offset=0,
    )

    buf = io.StringIO()
    # BOM so Excel opens UTF-8 Thai correctly
    buf.write("﻿")
    writer = csv.writer(buf)
    writer.writerow(_CSV_COLUMNS)
    for r in rows:
        detail = _parse_detail(r.get("detail_json"))
        writer.writerow([
            r["id"],
            r["created_at"].isoformat() if isinstance(r["created_at"], datetime) else r["created_at"],
            r.get("user_id") or "",
            safe_cell(r.get("user_username") or ""),
            safe_cell(r["action"]),
            safe_cell(r.get("entity") or ""),
            r.get("entity_id") or "",
            safe_cell(json.dumps(detail, ensure_ascii=False) if detail else ""),
        ])
    data = buf.getvalue().encode("utf-8")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"บันทึกกิจกรรม_{ts}.csv"
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8-sig",
        headers={
            "Content-Disposition": _content_disposition(filename),
            "Content-Length": str(len(data)),
        },
    )
