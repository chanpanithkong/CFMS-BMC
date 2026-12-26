"""Regular checks that tell staff about work nobody has picked up (NFR-38, NFR-39, NFR-40)."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.bil_pay_fin import Closing, Shift, Tender
from app.models.flr_ord_kds import Order, Station, Ticket
from app.models.iam_mnu_prc import MessageChannel, Notification, Outlet, Tenant
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Ingredient, Location, Lot, Movement, PickupQueue
from app.services.backups import backup_alert
from app.services.common import compute_trading_date


async def _notify(db: AsyncSession, tenant_id: uuid.UUID, outlet_id: uuid.UUID | None, category: str, title: str, message: str, href: str, severity: str = "danger") -> int:
    """One notification per subject, however often the check runs."""
    known = select(Notification.id).where(Notification.tenant_id == tenant_id, Notification.category == category, Notification.title == title)
    if (await db.execute(known.limit(1))).first():
        return 0
    db.add(Notification(tenant_id=tenant_id, outlet_id=outlet_id, severity=severity, category=category, title=title, message=message, href=href))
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


async def check_low_stock(db: AsyncSession, now: datetime) -> int:
    """FR-082: once a day per ingredient, for everything the outlet keeps in stock."""
    found = 0
    for outlet in (await db.execute(select(Outlet))).scalars().all():
        today = compute_trading_date(now, outlet.zone, outlet.trading_cutoff)
        usable = case(((Lot.state_code == "eligible") & (Lot.expiry.is_(None) | (Lot.expiry >= today)), Lot.current_qty), else_=0)
        rows = (
            await db.execute(
                select(Ingredient.name, Ingredient.base_unit, Ingredient.reorder_level, func.sum(usable))
                .join(Lot, Lot.ingredient_id == Ingredient.id)
                .join(Location, Location.id == Lot.location_id)
                .where(Location.outlet_id == outlet.id, Location.location_type.in_(["store", "prep"]), Ingredient.active.is_(True))
                .group_by(Ingredient.id, Ingredient.name, Ingredient.base_unit, Ingredient.reorder_level)
            )
        ).all()
        for name, unit, level, have in rows:
            left, minimum = Decimal(str(have or 0)), Decimal(str(level))
            if left <= minimum:
                found += await _notify(
                    db, outlet.tenant_id, outlet.id, "inventory", f"Low stock: {name} ({outlet.code}, {today.isoformat()})",
                    f"{left:,.0f} {unit} left, the minimum is {minimum:,.0f} {unit}.", "/inv/workspace", "warning",
                )
    return found


async def check_drawer_differences(db: AsyncSession, now: datetime) -> int:
    """FR-126: a counted drawer that differs from the expected cash and waits for a review."""
    rows = (
        await db.execute(
            select(Closing, Shift.doc_no, Shift.currency)
            .join(Shift, Shift.id == Closing.shift_id)
            .where(Closing.difference != 0, Closing.reviewed_by.is_(None), Closing.updated_at >= now - timedelta(days=1))
        )
    ).all()
    return sum(
        [
            await _notify(
                db, c.tenant_id, c.outlet_id, "cash", f"Drawer difference in shift {shift_no}",
                f"Counted {c.counted:,.2f} {currency}, expected {c.expected:,.2f} {currency}. A supervisor must review it.", "/fin/closings",
            )
            for c, shift_no, currency in rows
        ]
    )


async def check_ready_orders(db: AsyncSession, now: datetime) -> int:
    """Orders waiting at the counter. Only when a message channel asks for them: on screen the pickup board shows them already."""
    channels = (await db.execute(select(MessageChannel).where(MessageChannel.enabled.is_(True)))).scalars().all()
    wanted = {c.tenant_id for c in channels if "pickup" in (c.categories or [])}
    if not wanted:
        return 0
    rows = (
        await db.execute(
            select(PickupQueue, Order.doc_no)
            .join(Order, Order.id == PickupQueue.order_id)
            .where(PickupQueue.tenant_id.in_(wanted), PickupQueue.state == "ready", PickupQueue.ready_at >= now - timedelta(minutes=30))
        )
    ).all()
    return sum(
        [
            await _notify(
                db, q.tenant_id, q.outlet_id, "pickup", f"Order {q.public_code} is ready ({doc_no})", f"Hand it over at {q.counter_label}.", "/kds/workspace", "info",
            )
            for q, doc_no in rows
        ]
    )


async def check_backups(db: AsyncSession, now: datetime) -> int:
    """NFR-41: backups that stopped, cannot be restored or are not copied. Once a day until it is fixed."""
    problem = backup_alert(now)
    if not problem:
        return 0
    tenants = (await db.execute(select(Tenant.id))).scalars().all()
    return sum([await _notify(db, t, None, "system", f"Backups need attention ({now.date().isoformat()})", problem, "/settings") for t in tenants])


async def run_checks(db: AsyncSession, now: datetime | None = None, with_stock: bool = True) -> int:
    now = now or datetime.now(timezone.utc)
    created = await check_station_backlog(db, now) + await check_pending_tenders(db, now) + await check_low_stock(db, now)
    created += await check_drawer_differences(db, now) + await check_ready_orders(db, now) + await check_backups(db, now)
    if with_stock:
        created += await check_stock_drift(db, now)
    await db.commit()
    return created
