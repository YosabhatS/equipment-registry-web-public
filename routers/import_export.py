"""
routers/import_export.py — Import/Export Excel endpoints

POST /api/import/preview  — parse file, return first 10 rows (no DB write)
POST /api/import          — parse + import, return {imported, skipped, errors}
GET  /api/export          — StreamingResponse xlsx or csv with Thai filename
"""

import logging
import os
import tempfile
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from web.config import settings
from web.database import queries as db_queries
from web.database.engine import get_db
from web.dependencies import get_current_user, require_admin
from web.lib.excel_exporter import export_csv_to_bytes, export_xlsx_to_buffer
from web.lib.excel_importer import get_preview_rows, import_records, parse_excel_sync
from web.limiter import limiter

router = APIRouter()
logger = logging.getLogger(__name__)

_MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB


def _content_disposition(filename: str) -> str:
    """RFC 5987 encoded Content-Disposition header value."""
    encoded = quote(filename, safe="")
    return f"attachment; filename*=UTF-8''{encoded}"


# ── Preview ───────────────────────────────────────────────────────────────────

@router.post("/import/preview")
@limiter.limit(settings.import_preview_rate_limit)
async def preview_import(
    request: Request,
    file: UploadFile = File(...),
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    contents = await file.read()
    if len(contents) > _MAX_FILE_BYTES:
        raise HTTPException(413, "ไฟล์ใหญ่เกิน 10 MB")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".xls", ".xlsx", ".xlsm"):
        raise HTTPException(400, "รองรับเฉพาะ .xls / .xlsx")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name

        lookups = await db_queries.get_lookup_values(db)
        records, _ = await run_in_threadpool(parse_excel_sync, tmp_path, lookups)
        rows = get_preview_rows(records, max_rows=10)
        return {"rows": rows, "total": len(records)}

    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


# ── Import ────────────────────────────────────────────────────────────────────

@router.post("/import")
@limiter.limit(settings.import_rate_limit)
async def do_import(
    request: Request,
    file: UploadFile = File(...),
    current_user: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    contents = await file.read()
    if len(contents) > _MAX_FILE_BYTES:
        raise HTTPException(413, "ไฟล์ใหญ่เกิน 10 MB")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".xls", ".xlsx", ".xlsm"):
        raise HTTPException(400, "รองรับเฉพาะ .xls / .xlsx")

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(contents)
            tmp_path = tmp.name

        lookups = await db_queries.get_lookup_values(db)
        records, parse_warnings = await run_in_threadpool(parse_excel_sync, tmp_path, lookups)
        result = await import_records(db, records, parse_warnings, user_id=current_user["id"])
        try:
            await db_queries.write_audit_log(
                db, current_user["id"], "import",
                detail={"filename": file.filename, "imported": result["imported"], "skipped": result["skipped"]},
            )
        except Exception:
            logger.error("Failed to write audit log for import", exc_info=True)
        return result

    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


# ── Export ────────────────────────────────────────────────────────────────────

@router.get("/export")
@limiter.limit(settings.export_rate_limit)
async def export(
    request: Request,
    fmt: str = "xlsx",
    q: str = "",
    fiscal_year: int | None = None,
    status_id: int | None = None,
    acquisition_method_id: int | None = None,
    fund_type_id: int | None = None,
    _: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = {
        "fiscal_year":           fiscal_year,
        "status_id":             status_id,
        "acquisition_method_id": acquisition_method_id,
        "fund_type_id":          fund_type_id,
    }
    # Reject exports that would load too many rows into memory at once.
    total = await db_queries.count_equipment(db, search_text=q, filters=filters)
    if total > settings.export_max_rows:
        raise HTTPException(
            413,
            f"ผลลัพธ์มากเกิน ({total:,} แถว, สูงสุด {settings.export_max_rows:,}). "
            f"กรุณากรองให้แคบลงก่อน export",
        )
    rows = await db_queries.export_equipment(
        db, search_text=q, filters=filters, limit=settings.export_max_rows,
    )
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    if fmt == "csv":
        data = await run_in_threadpool(export_csv_to_bytes, rows)
        filename = f"ทะเบียนครุภัณฑ์_{ts}.csv"
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8-sig",
            headers={
                "Content-Disposition": _content_disposition(filename),
                "Content-Length": str(len(data)),
            },
        )
    else:
        buf = await run_in_threadpool(export_xlsx_to_buffer, rows)
        content = buf.read()
        filename = f"ทะเบียนครุภัณฑ์_{ts}.xlsx"
        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": _content_disposition(filename),
                "Content-Length": str(len(content)),
            },
        )
