from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import verify_api_key
from app.schemas.preference import PreferenceOut, PreferencesOut, PreferencesUpdate
from app.services import preference_service

router = APIRouter(tags=["preferences"], dependencies=[Depends(verify_api_key)])


@router.get("/users/{user_id}/preferences", response_model=PreferencesOut)
async def get_preferences(user_id: str, db: AsyncSession = Depends(get_db)):
    prefs = await preference_service.get_preferences_with_defaults(db, user_id)
    return PreferencesOut(user_id=user_id, preferences=[PreferenceOut(**p) for p in prefs])


@router.post("/users/{user_id}/preferences", response_model=PreferencesOut)
async def set_preferences(user_id: str, payload: PreferencesUpdate, db: AsyncSession = Depends(get_db)):
    prefs = await preference_service.set_preferences(db, user_id, payload.preferences)
    return PreferencesOut(user_id=user_id, preferences=[PreferenceOut(**p) for p in prefs])
