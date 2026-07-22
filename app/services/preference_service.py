from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import Channel
from app.repositories import preference_repository as pref_repo

ALL_CHANNELS = [c.value for c in Channel]


async def get_preferences_with_defaults(db: AsyncSession, user_id: str) -> list[dict]:
    existing = {p.channel: p for p in await pref_repo.get_preferences(db, user_id)}
    result = []
    for channel in ALL_CHANNELS:
        pref = existing.get(channel)
        result.append(
            {
                "channel": channel,
                "opted_in": pref.opted_in if pref else True,
                "updated_at": pref.updated_at if pref else None,
            }
        )
    return result


async def set_preferences(db: AsyncSession, user_id: str, items: list) -> list[dict]:
    for item in items:
        await pref_repo.upsert_preference(db, user_id, item.channel.value, item.opted_in)
    await db.commit()
    return await get_preferences_with_defaults(db, user_id)
