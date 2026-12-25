"""Regular checks that tell staff about work nobody has picked up (NFR-38, NFR-39, NFR-40)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.bil_pay_fin import Tender
from app.models.flr_ord_kds import Station, Ticket
from app.models.iam_mnu_prc import Notification
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Ingredient, Location, Lot, Movement


async def _notify(db: AsyncSession, tenant_id: uuid.UUID, outlet_id: uuid.UUID | None, category: str, title: str, message: str, href: str) -> int:
    """One notification per subject, however often the check runs."""
    known = select(Notification.id).where(Notification.tenant_id == tenant_id, Notification.category == category, Notification.title == title)
    if (await db.execute(known.limit(1))).first():
        return 0
    db.add(Notification(tenant_id=tenant_id, outlet_id=outlet_id, severity="danger", category=category, title=title, message=message, href=href))
    await db.flush()
    return 1


async def check_station_backlog(db: AsyncSession, now: datetime) -> int:
    """NFR-38: a ticket that its station has not acknowledged in time."""
    late = now - timedelta(seconds=settings.STATION_ACK_SECONDS)
    rows = (
        await db.execute(
            select(Ticket, Station.name)
            .join(Station, Station.id == Ticket.station_id)
            .where(Ticket.status == "queued", Ticket.sent_at <= late, Ticket.sent_at >= now - timedelta(days=1))
        )
    ).all()
    return sum(
        [
            await _notify(
                db, t.tenant_id, t.outlet_id, "kitchen", f"Ticket {t.doc_no} not acknowledged",
                f"{station} has not acknowledged this ticket for more than {settings.STATION_ACK_SECONDS} seconds.", "/kds/workspace",
            )
            for t, station in rows
        ]
    )


async def check_pending_tenders(db: AsyncSession, now: datetime) -> int:
    """NFR-39: a payment that is still without a confirmation."""
    late = now - timedelta(minutes=settings.PENDING_TENDER_MINUTES)
    rows = (await db.execute(select(Tender).where(Tender.status.in_(["pending", "uncertain"]), Tender.created_at <= late))).scalars().all()
    for t in rows:
        if t.status == "pending":
            t.status = "uncertain"
            t.row_version += 1
    return sum(
        [
            await _notify(
                db, t.tenant_id, t.outlet_id, "payment", f"Payment {t.doc_no} still unconfirmed",
                f"No provider confirmation after {settings.PENDING_TENDER_MINUTES} minutes. Check the payment before serving or charging again.", "/pay/tenders",
            )
            for t in rows
        ]
    )


async def check_stock_drift(db: AsyncSession, now: datetime) -> int:
    """NFR-40: every lot whose stored balance differs from the sum of its movements."""
    totals = select(Movement.lot_id, func.sum(Movement.signed_qty).label("total")).group_by(Movement.lot_id).subquery()
    rows = (
        await db.execute(
            select(Lot, Ingredient.name, Location.outlet_id, totals.c.total)
            .join(Ingredient, Ingredient.id == Lot.ingredient_id)
            .join(Location, Location.id == Lot.location_id)
            .outerjoin(totals, totals.c.lot_id == Lot.id)
        )
    ).all()
    found = 0
    for lot, name, outlet_id, total in rows:
        stored, rebuilt = Decimal(str(lot.current_qty)), Decimal(str(total or 0))
        if abs(stored - rebuilt) >= Decimal("0.000001"):
            found += await _notify(
                db, lot.tenant_id, outlet_id, "inventory", f"Stock difference in lot {lot.lot_code} on {now.date().isoformat()}",
                f"{name}: the balance is {stored.normalize():f}, but its movements add up to {rebuilt.normalize():f}.", "/inv/lots",
            )
    return found


async def run_checks(db: AsyncSession, now: datetime | None = None, with_stock: bool = True) -> int:
    now = now or datetime.now(timezone.utc)
    created = await check_station_backlog(db, now) + await check_pending_tenders(db, now)
    if with_stock:
        created += await check_stock_drift(db, now)
    await db.commit()
    return created
