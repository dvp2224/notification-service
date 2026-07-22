from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification


async def get_stats(
    db: AsyncSession,
    since: datetime | None = None,
    until: datetime | None = None,
    channel: str | None = None,
) -> list[dict]:
    conditions = []
    if since:
        conditions.append(Notification.created_at >= since)
    if until:
        conditions.append(Notification.created_at <= until)
    if channel:
        conditions.append(Notification.channel == channel)

    stmt = (
        select(Notification.channel, Notification.status, func.count().label("count"))
        .where(*conditions)
        .group_by(Notification.channel, Notification.status)
    )
    result = await db.execute(stmt)
    return [{"channel": row.channel, "status": row.status, "count": row.count} for row in result.all()]
