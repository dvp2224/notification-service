import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.dependencies import get_notification_service, verify_api_key
from app.schemas.notification import (
    BatchNotificationCreate,
    BatchNotificationOut,
    BatchResultItem,
    NotificationCreate,
    NotificationListOut,
    NotificationOut,
    NotificationRequestOut,
)
from app.services.notification_service import NotificationService, TemplateNotFoundError
from app.services.rate_limiter import RateLimitExceeded
from app.services.template_service import TemplateRenderError

logger = logging.getLogger(__name__)

router = APIRouter(tags=["notifications"], dependencies=[Depends(verify_api_key)])


async def _create_one(
    service: NotificationService, payload: NotificationCreate
) -> tuple[NotificationRequestOut, bool]:
    try:
        request, notifications, replayed = await service.create_request(payload)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for user. Retry after {exc.retry_after_seconds:.0f}s",
        ) from exc
    except TemplateNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TemplateRenderError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return (
        NotificationRequestOut(
            request_id=request.id,
            idempotent_replay=replayed,
            notifications=[NotificationOut.model_validate(n) for n in notifications],
        ),
        replayed,
    )


@router.post("/notifications", response_model=NotificationRequestOut, status_code=status.HTTP_201_CREATED)
async def create_notification(
    payload: NotificationCreate,
    response: Response,
    service: NotificationService = Depends(get_notification_service),
):
    result, replayed = await _create_one(service, payload)
    if replayed:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/notifications/batch", response_model=BatchNotificationOut, status_code=status.HTTP_201_CREATED)
async def create_notifications_batch(
    payload: BatchNotificationCreate,
    service: NotificationService = Depends(get_notification_service),
):
    results: list[BatchResultItem] = []
    for index, item in enumerate(payload.notifications):
        try:
            result, _ = await _create_one(service, item)
            results.append(
                BatchResultItem(
                    index=index,
                    success=True,
                    request_id=result.request_id,
                    notifications=result.notifications,
                )
            )
        except HTTPException as exc:
            results.append(BatchResultItem(index=index, success=False, error=str(exc.detail)))
    return BatchNotificationOut(results=results)


@router.get("/notifications/{notification_id}", response_model=NotificationOut)
async def get_notification(
    notification_id: str,
    service: NotificationService = Depends(get_notification_service),
):
    notification = await service.get_notification(notification_id)
    if notification is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return NotificationOut.model_validate(notification)


@router.get("/users/{user_id}/notifications", response_model=NotificationListOut)
async def get_user_notifications(
    user_id: str,
    channel: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: NotificationService = Depends(get_notification_service),
):
    items, total = await service.list_user_notifications(user_id, channel, status_filter, limit, offset)
    return NotificationListOut(
        items=[NotificationOut.model_validate(n) for n in items], total=total, limit=limit, offset=offset
    )
