import atexit
import os
import tempfile

_tmp_dir = tempfile.mkdtemp(prefix="notification-service-tests-")
_db_path = os.path.join(_tmp_dir, "test.db")
atexit.register(lambda: os.path.exists(_db_path) and os.remove(_db_path))

# File-backed (not :memory:) so each AsyncSession gets its own real
# connection from the pool, matching how a real deployment (Postgres) works.
# A single shared in-memory connection cannot safely handle the concurrent
# transactions that arise once the background worker and API requests
# overlap (see app/database.py for the in-memory StaticPool case).
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_db_path}")
os.environ.setdefault("PROVIDER_FAILURE_RATE", "0.0")
os.environ.setdefault("RATE_LIMIT_PER_HOUR", "100")
os.environ.setdefault("RETRY_BASE_DELAY_SECONDS", "0.01")

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest_asyncio.fixture
async def app():
    application = create_app()
    async with application.router.lifespan_context(application):
        yield application
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
