from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from web.database.engine import get_db
from web.database import queries as db_queries
from web.dependencies import get_current_user
from web.schemas.lookup import LookupValues

router = APIRouter()


@router.get("/lookups", response_model=LookupValues)
async def get_lookups(
    _: dict = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await db_queries.get_lookup_values(db)
