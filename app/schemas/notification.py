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

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "user_id": "user-42",
                    "channels": ["email", "sms"],
                    "priority": "high",
                    "template_name": "order_shipped",
                    "template_vars": {"name": "Ada", "order_id": "A1002"},
                    "idempotency_key": "order-A1002-shipped",
                },
                {
                    "user_id": "user-42",
                    "channels": ["push"],
                    "priority": "normal",
                    "body": "Your package has arrived.",
                },
            ]
        }
    }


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

    model_config = {
        "from_attributes": True,
        "json_schema_extra": {
            "examples": [
                {
                    "id": "9457423c-ae1c-473b-b0e3-e02e0303156c",
                    "request_id": "1850bd45-ec61-4e72-b27d-eb26ca016571",
                    "user_id": "user-42",
                    "channel": "email",
                    "priority": "high",
                    "status": "delivered",
                    "subject": "Your order A1002 has shipped",
                    "rendered_body": "Hello Ada, your order A1002 has shipped and is on its way.",
                    "attempts": 1,
                    "max_retries": 3,
                    "last_error": None,
                    "created_at": "2026-07-22T20:23:13",
                    "updated_at": "2026-07-22T20:23:13",
                    "sent_at": "2026-07-22T20:23:13.848817",
                    "delivered_at": "2026-07-22T20:23:13.872568",
                }
            ]
        },
    }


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

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "notifications": [
                        {"user_id": "user-1", "channels": ["email"], "body": "Hi Ada"},
                        {"user_id": "user-2", "channels": ["sms"], "body": "Hi Sam"},
                    ]
                }
            ]
        }
    }


class BatchResultItem(BaseModel):
    index: int
    success: bool
    request_id: str | None = None
    notifications: list[NotificationOut] = Field(default_factory=list)
    error: str | None = None


class BatchNotificationOut(BaseModel):
    results: list[BatchResultItem]
