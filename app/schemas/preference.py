from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Channel


class PreferenceItem(BaseModel):
    channel: Channel
    opted_in: bool


class PreferencesUpdate(BaseModel):
    preferences: list[PreferenceItem] = Field(..., min_length=1)


class PreferenceOut(BaseModel):
    channel: Channel
    opted_in: bool
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class PreferencesOut(BaseModel):
    user_id: str
    preferences: list[PreferenceOut]
