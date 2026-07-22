import secrets

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WebhookSubscription
from app.repositories import webhook_repository as webhook_repo


async def register_webhook(
    db: AsyncSession, user_id: str | None, url: str, events: list[str]
) -> WebhookSubscription:
    secret = secrets.token_hex(32)
    return await webhook_repo.create_webhook(db, user_id, url, secret, events)


async def list_webhooks(db: AsyncSession, user_id: str | None = None) -> list[WebhookSubscription]:
    return await webhook_repo.list_webhooks(db, user_id)


async def delete_webhook(db: AsyncSession, webhook_id: str) -> bool:
    return await webhook_repo.delete_webhook(db, webhook_id)
