from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Template


async def get_template(db: AsyncSession, name: str) -> Template | None:
    return await db.get(Template, name)
