import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from web.database.engine import get_db
from web.database import queries as db_queries
from web.dependencies import get_current_user, require_admin
from web.schemas.equipment import (
    EquipmentCreate, EquipmentDetail, EquipmentUpdate, SearchResult,
)
from web.services import equipment_service as svc
from web.services.equipment_service import ValidationError

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("", response_model=SearchResult)
async def search(
    q: str = "",
    page: int = Query(0, ge=0),
    fiscal_year: int | None = Query(None, ge=2400, le=2700),
    status_id: int | None = Query(None, gt=0),
    acquisition_method_id: int | None = Query(None, gt=0),
    fund_type_id: int | None = Query(None, gt=0),
    location_id: int | None = Query(None, gt=0),
    order_by: str | None = None,
    order_dir: str = "ASC",
    _: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filters = {
        "fiscal_year":           fiscal_year,
        "status_id":             status_id,
        "acquisition_method_id": acquisition_method_id,
        "fund_type_id":          fund_type_id,
        "location_id":           location_id,
    }
    result = await svc.search(db, q, filters, order_by, order_dir, page)
    return SearchResult(
        rows=result.rows,
        total=result.total,
        total_pages=result.total_pages,
        page=result.page,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create(
    body: EquipmentCreate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        name = await svc.save_equipment(db, body.model_dump(), user_id=current_user["id"])
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    except IntegrityError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"เลขทะเบียน '{body.registration_no}' มีอยู่แล้วในระบบ")
    try:
        await db_queries.write_audit_log(db, current_user["id"], "create", "equipment",
                                         detail={"registration_no": body.registration_no, "name": body.name})
    except Exception:
        logger.error("Failed to write audit log for equipment create", exc_info=True)
    return {"name": name}


@router.get("/{eq_id}", response_model=EquipmentDetail)
async def get_one(
    eq_id: int,
    _: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await db_queries.get_equipment_by_id(db, eq_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ไม่พบครุภัณฑ์")
    return row


@router.put("/{eq_id}")
async def update(
    eq_id: int,
    body: EquipmentUpdate,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if await db_queries.get_equipment_by_id(db, eq_id) is None:
        raise HTTPException(status_code=404, detail="ไม่พบครุภัณฑ์")
    try:
        await svc.update_equipment(db, eq_id, body.model_dump(), user_id=current_user["id"])
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
    try:
        await db_queries.write_audit_log(db, current_user["id"], "update", "equipment", eq_id)
    except Exception:
        logger.error("Failed to write audit log for equipment update", exc_info=True)
    return {"ok": True}


@router.delete("/{eq_id}")
async def delete(
    eq_id: int,
    current_user: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = await db_queries.get_equipment_by_id(db, eq_id)
    if row is None:
        raise HTTPException(status_code=404, detail="ไม่พบครุภัณฑ์")
    await svc.delete_equipment(db, eq_id)
    try:
        await db_queries.write_audit_log(db, current_user["id"], "delete", "equipment", eq_id,
                                         detail={"registration_no": row.get("registration_no")})
    except Exception:
        logger.error("Failed to write audit log for equipment delete", exc_info=True)
    return {"ok": True}
