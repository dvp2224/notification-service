from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Notification, NotificationRequest, NotificationStatus


async def get_request_by_idempotency_key(
    db: AsyncSession, user_id: str, idempotency_key: str
) -> NotificationRequest | None:
    stmt = select(NotificationRequest).where(
        NotificationRequest.user_id == user_id,
        NotificationRequest.idempotency_key == idempotency_key,
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def get_notifications_for_request(db: AsyncSession, request_id: str) -> list[Notification]:
    stmt = select(Notification).where(Notification.request_id == request_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_notification(db: AsyncSession, notification_id: str) -> Notification | None:
    return await db.get(Notification, notification_id)


async def list_user_notifications(
    db: AsyncSession,
    user_id: str,
    channel: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Notification], int]:
    conditions = [Notification.user_id == user_id]
    if channel:
        conditions.append(Notification.channel == channel)
    if status:
        conditions.append(Notification.status == status)

    count_stmt = select(func.count()).select_from(Notification).where(*conditions)
    total = (await db.execute(count_stmt)).scalar_one()

    stmt = (
        select(Notification)
        .where(*conditions)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all()), total


async def get_pending_notifications(db: AsyncSession) -> list[Notification]:
    stmt = select(Notification).where(Notification.status == NotificationStatus.pending.value)
    result = await db.execute(stmt)
    return list(result.scalars().all())
