from datetime import datetime

from pydantic import BaseModel, Field

from app.models.enums import Channel


class PreferenceItem(BaseModel):
    channel: Channel
    opted_in: bool


class PreferencesUpdate(BaseModel):
    preferences: list[PreferenceItem] = Field(..., min_length=1)

    model_config = {
        "json_schema_extra": {
            "examples": [{"preferences": [{"channel": "sms", "opted_in": False}]}]
        }
    }


class PreferenceOut(BaseModel):
    channel: Channel
    opted_in: bool
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class PreferencesOut(BaseModel):
    user_id: str
    preferences: list[PreferenceOut]

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "user_id": "user-42",
                    "preferences": [
                        {"channel": "email", "opted_in": True, "updated_at": None},
                        {"channel": "sms", "opted_in": False, "updated_at": "2026-07-22T20:23:13"},
                        {"channel": "push", "opted_in": True, "updated_at": None},
                    ],
                }
            ]
        }
    }
