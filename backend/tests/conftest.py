"""Shared test setup: one seeded database is built per run and copied for each test, so tests stay independent and fast."""
import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["AUTO_SEED"] = "false"
os.environ["ALLOW_DEMO_LOGINS"] = "true"
os.environ["PAYMENT_WEBHOOK_SECRET"] = "test-only-webhook-secret"
os.environ["PAYMENT_TEST_MODE"] = "true"

import asyncio  # noqa: E402
import shutil  # noqa: E402

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.seed import seed_initial_data  # noqa: E402
from tests.helpers import Api  # noqa: E402


@pytest.fixture(scope="session")
def seeded_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "seeded.sqlite"

    async def build() -> None:
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as session:
            await seed_initial_data(session)
        await engine.dispose()

    asyncio.run(build())
    return path


@pytest_asyncio.fixture
async def client_and_db(seeded_file, tmp_path):
    db_file = tmp_path / "test.sqlite"
    shutil.copyfile(seeded_file, db_file)
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    sessions = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def _get_db():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = _get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, sessions
    app.dependency_overrides.clear()
    await engine.dispose()


@pytest_asyncio.fixture
async def api(client_and_db):
    ac, sessions = client_and_db
    return Api(ac, sessions)
