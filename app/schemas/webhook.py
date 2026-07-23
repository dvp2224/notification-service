from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl, model_validator

ALLOWED_EVENTS = {
    "notification.sent",
    "notification.delivered",
    "notification.failed",
    "notification.skipped",
}


class WebhookCreate(BaseModel):
    user_id: str | None = Field(
        default=None, description="Only receive events for this user. Omit for all users."
    )
    url: HttpUrl
    events: list[str] = Field(default_factory=lambda: sorted(ALLOWED_EVENTS))

    @model_validator(mode="after")
    def check_events(self) -> "WebhookCreate":
        unknown = set(self.events) - ALLOWED_EVENTS
        if unknown:
            raise ValueError(f"Unknown event type(s): {sorted(unknown)}. Allowed: {sorted(ALLOWED_EVENTS)}")
        if not self.events:
            raise ValueError("At least one event type must be specified")
        return self

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "user_id": "user-42",
                    "url": "https://example.com/my-callback",
                    "events": ["notification.sent", "notification.delivered", "notification.failed"],
                }
            ]
        }
    }


class WebhookOut(BaseModel):
    id: str
    user_id: str | None
    url: str
    events: list[str]
    is_active: bool
    created_at: datetime

    model_config = {
        "from_attributes": True,
        "json_schema_extra": {
            "examples": [
                {
                    "id": "70d90dc1-0ea6-44da-bf92-35a938210299",
                    "user_id": "user-42",
                    "url": "https://example.com/my-callback",
                    "events": ["notification.sent", "notification.delivered"],
                    "is_active": True,
                    "created_at": "2026-07-23T18:39:26",
                }
            ]
        },
    }


class WebhookCreatedOut(WebhookOut):
    secret: str = Field(description="Shown only once. Use it to verify the X-Webhook-Signature header.")

    model_config = {
        "from_attributes": True,
        "json_schema_extra": {
            "examples": [
                {
                    "id": "70d90dc1-0ea6-44da-bf92-35a938210299",
                    "user_id": "user-42",
                    "url": "https://example.com/my-callback",
                    "events": ["notification.sent", "notification.delivered"],
                    "is_active": True,
                    "created_at": "2026-07-23T18:39:26",
                    "secret": "33677f3dad3827b27fc6e9d075c97764fee4d7185e1603ad8f556547864dc5cb",
                }
            ]
        },
    }


class WebhookListOut(BaseModel):
    items: list[WebhookOut]
