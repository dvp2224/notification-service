from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.models.enums import Channel, NotificationStatus, Priority


class NotificationCreate(BaseModel):
    user_id: str = Field(..., min_length=1)
    channels: list[Channel] | None = Field(
        default=None,
        description="Channels to deliver to. Defaults to all channels the user has not opted out of.",
    )
    priority: Priority = Priority.normal
    template_name: str | None = None
    template_vars: dict[str, Any] = Field(default_factory=dict)
    subject: str | None = None
    body: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def check_content_source(self) -> "NotificationCreate":
        if not self.template_name and not self.body:
            raise ValueError("Either 'template_name' or 'body' must be provided")
        return self


class NotificationOut(BaseModel):
    id: str
    request_id: str
    user_id: str
    channel: Channel
    priority: Priority
    status: NotificationStatus
    subject: str | None
    rendered_body: str
    attempts: int
    max_retries: int
    last_error: str | None
    created_at: datetime
    updated_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None

    model_config = {"from_attributes": True}


class NotificationRequestOut(BaseModel):
    request_id: str
    idempotent_replay: bool = False
    notifications: list[NotificationOut]


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    total: int
    limit: int
    offset: int


class BatchNotificationCreate(BaseModel):
    notifications: list[NotificationCreate] = Field(..., min_length=1)


class BatchResultItem(BaseModel):
    index: int
    success: bool
    request_id: str | None = None
    notifications: list[NotificationOut] = Field(default_factory=list)
    error: str | None = None


class BatchNotificationOut(BaseModel):
    results: list[BatchResultItem]
