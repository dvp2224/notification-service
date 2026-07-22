from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import verify_api_key
from app.services import analytics_service

router = APIRouter(tags=["analytics"], dependencies=[Depends(verify_api_key)])


@router.get("/analytics")
async def get_analytics(
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    channel: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    stats = await analytics_service.get_stats(db, since, until, channel)
    total = sum(s["count"] for s in stats)
    return {"total": total, "breakdown": stats}
