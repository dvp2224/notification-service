from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool

from app.config import get_settings

settings = get_settings()

_connect_args: dict = {}
_engine_kwargs: dict = {"echo": False}

if settings.database_url.startswith("sqlite"):
    _connect_args["check_same_thread"] = False
    _connect_args["timeout"] = 30  # wait instead of erroring under concurrent writes
    if ":memory:" in settings.database_url:
        # A single shared connection is required for in-memory SQLite so that
        # every request (each with its own AsyncSession) sees the same data.
        # Note: this makes concurrent transactions on the connection unsafe,
        # which is fine for simple sequential tests but not for tests that
        # exercise real concurrency (see tests/conftest.py, which uses a
        # file-backed SQLite DB instead so each session gets its own
        # connection from a real pool).
        _engine_kwargs["poolclass"] = StaticPool

_engine_kwargs["connect_args"] = _connect_args

engine = create_async_engine(settings.database_url, **_engine_kwargs)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_models() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
