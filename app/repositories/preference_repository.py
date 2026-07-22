from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UserPreference


async def get_preferences(db: AsyncSession, user_id: str) -> list[UserPreference]:
    stmt = select(UserPreference).where(UserPreference.user_id == user_id)
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def get_preference(db: AsyncSession, user_id: str, channel: str) -> UserPreference | None:
    stmt = select(UserPreference).where(
        UserPreference.user_id == user_id, UserPreference.channel == channel
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def upsert_preference(db: AsyncSession, user_id: str, channel: str, opted_in: bool) -> UserPreference:
    pref = await get_preference(db, user_id, channel)
    if pref:
        pref.opted_in = opted_in
    else:
        pref = UserPreference(user_id=user_id, channel=channel, opted_in=opted_in)
        db.add(pref)
    await db.flush()
    return pref
