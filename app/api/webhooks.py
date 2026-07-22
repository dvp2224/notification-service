from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import verify_api_key
from app.schemas.webhook import WebhookCreate, WebhookCreatedOut, WebhookListOut, WebhookOut
from app.services import webhook_service

router = APIRouter(tags=["webhooks"], dependencies=[Depends(verify_api_key)])


@router.post("/webhooks", response_model=WebhookCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_webhook(payload: WebhookCreate, db: AsyncSession = Depends(get_db)):
    webhook = await webhook_service.register_webhook(
        db, payload.user_id, str(payload.url), payload.events
    )
    return WebhookCreatedOut.model_validate(webhook)


@router.get("/webhooks", response_model=WebhookListOut)
async def list_webhooks(user_id: str | None = None, db: AsyncSession = Depends(get_db)):
    webhooks = await webhook_service.list_webhooks(db, user_id)
    return WebhookListOut(items=[WebhookOut.model_validate(w) for w in webhooks])


@router.delete("/webhooks/{webhook_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(webhook_id: str, db: AsyncSession = Depends(get_db)):
    deleted = await webhook_service.delete_webhook(db, webhook_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Webhook not found")
