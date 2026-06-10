from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from web.database.engine import get_db
from web.database import queries as db_queries
from web.dependencies import get_current_user, require_admin
from web.schemas.equipment import LocationHistoryItem

router = APIRouter()


class LocationCreate(BaseModel):
    building: str = Field(min_length=1, max_length=100)


@router.post("/locations")
async def create_location(
    body: LocationCreate,
    _: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    loc_id = await db_queries.upsert_location(db, body.building)
    return {"id": loc_id, "building": body.building}


@router.get("/equipment/{eq_id}/history", response_model=list[LocationHistoryItem])
async def get_history(
    eq_id: int,
    _: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await db_queries.get_location_history(db, eq_id)
