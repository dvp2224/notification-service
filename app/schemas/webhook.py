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


class WebhookOut(BaseModel):
    id: str
    user_id: str | None
    url: str
    events: list[str]
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class WebhookCreatedOut(WebhookOut):
    secret: str = Field(description="Shown only once. Use it to verify the X-Webhook-Signature header.")


class WebhookListOut(BaseModel):
    items: list[WebhookOut]
