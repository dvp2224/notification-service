from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WebhookSubscription


async def create_webhook(
    db: AsyncSession, user_id: str | None, url: str, secret: str, events: list[str]
) -> WebhookSubscription:
    webhook = WebhookSubscription(user_id=user_id, url=url, secret=secret, events=events)
    db.add(webhook)
    await db.commit()
    return webhook


async def get_webhook(db: AsyncSession, webhook_id: str) -> WebhookSubscription | None:
    return await db.get(WebhookSubscription, webhook_id)


async def list_webhooks(db: AsyncSession, user_id: str | None = None) -> list[WebhookSubscription]:
    stmt = select(WebhookSubscription)
    if user_id is not None:
        stmt = stmt.where(WebhookSubscription.user_id == user_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_active_subscriptions_for_user(db: AsyncSession, user_id: str) -> list[WebhookSubscription]:
    stmt = select(WebhookSubscription).where(
        WebhookSubscription.is_active.is_(True),
        or_(WebhookSubscription.user_id == user_id, WebhookSubscription.user_id.is_(None)),
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def delete_webhook(db: AsyncSession, webhook_id: str) -> bool:
    webhook = await get_webhook(db, webhook_id)
    if webhook is None:
        return False
    await db.delete(webhook)
    await db.commit()
    return True
