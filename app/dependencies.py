from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db
from app.services.notification_service import NotificationService


async def verify_api_key(request: Request, settings: Settings = Depends(get_settings)) -> None:
    if not settings.api_key:
        return
    provided = request.headers.get("x-api-key")
    if provided != settings.api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key")


async def get_notification_service(
    request: Request, db: AsyncSession = Depends(get_db)
) -> NotificationService:
    state = request.app.state
    return NotificationService(
        db=db,
        queue=state.queue,
        rate_limiter=state.rate_limiter,
        circuit_breaker=state.circuit_breaker,
        providers=state.providers,
        max_retries=state.settings.max_retries,
        retry_base_delay_seconds=state.settings.retry_base_delay_seconds,
        background_tasks=state.background_tasks,
        webhook_dispatcher=state.webhook_dispatcher,
    )
