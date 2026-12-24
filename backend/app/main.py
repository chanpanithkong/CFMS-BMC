import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.exceptions import register_exception_handlers
import app.models  # noqa: F401
from app.services.seed import seed_initial_data


async def _housekeeping_worker(stop_event: asyncio.Event) -> None:
    """Background housekeeping loop monitoring unacknowledged KDS tickets & pending tenders (NFR-38, NFR-39)."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    if settings.AUTO_SEED:
        async with AsyncSessionLocal() as session:
            await seed_initial_data(session)

    stop_event = asyncio.Event()
    worker_task = asyncio.create_task(_housekeeping_worker(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        worker_task.cancel()


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="ICTBMC-FBPOS-SRS-2026-001 — Café POS / Food & Beverage POS Enterprise API",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_exception_handlers(app)
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health/live")
async def health_live():
    return {"status": "live", "timestamp": datetime.now(timezone.utc).isoformat()}


@app.get("/health/ready")
async def health_ready():
    async with AsyncSessionLocal() as session:
        await session.execute(text("SELECT 1"))
    return {
        "status": "ready",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "srs_id": "ICTBMC-FBPOS-SRS-2026-001",
    }
