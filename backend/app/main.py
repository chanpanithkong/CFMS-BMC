import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import AsyncSessionLocal, Base, engine
from app.core.exceptions import register_exception_handlers
import app.models  # noqa: F401
from app.services.housekeeping import run_checks
from app.services.messaging import run_messaging
from app.services.seed import seed_initial_data

logger = logging.getLogger("cfms")


async def _housekeeping_worker(stop_event: asyncio.Event) -> None:
    """Looks for unacknowledged tickets and unconfirmed payments, and once a day for stock differences (NFR-38..NFR-40)."""
    stock_checked_on = None
    while not stop_event.is_set():
        today = datetime.now(timezone.utc).date()
        try:
            async with AsyncSessionLocal() as session:
                await run_checks(session, with_stock=stock_checked_on != today)
            stock_checked_on = today
        except Exception:
            logger.exception("Housekeeping check failed; it runs again shortly.")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=15.0)
        except asyncio.TimeoutError:
            pass


async def _messaging_worker(stop_event: asyncio.Event) -> None:
    """Sends new alerts to Telegram, webhook, SMS and email, apart from housekeeping so a slow provider delays nothing else."""
    while not stop_event.is_set():
        try:
            await run_messaging(AsyncSessionLocal)
        except Exception:
            logger.exception("Sending messages failed; it runs again shortly.")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=10.0)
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
    workers = [asyncio.create_task(_housekeeping_worker(stop_event)), asyncio.create_task(_messaging_worker(stop_event))]
    try:
        yield
    finally:
        stop_event.set()
        for worker in workers:
            worker.cancel()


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
