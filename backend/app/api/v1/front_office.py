"""
The live board of the front office app (tablets and phones): tables, running orders and drawers in one answer.

The app asks for this every few seconds, so everything is read with a fixed number of queries, however busy the outlet is.
Each part follows the caller's own permissions: a barista gets no totals, a server gets no drawers.
"""
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.billing_pay_fin import _resolve_fx_conversion
from app.api.v1.crud_helpers import target_outlet_id
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user
from app.core.exceptions import AppError
from app.models.bil_pay_fin import Check, Shift, Tender
from app.models.flr_ord_kds import Area, DiningTable, Order, OrderLine, SeatAllocation, Station, TableSession, Ticket, TicketItem
from app.models.iam_mnu_prc import MenuItem, Outlet, Terminal, User, Variant
from app.schemas.common import ok
from app.services.common import compute_trading_date

router = APIRouter(tags=["Front office app"])

MAX_ORDERS = 200
UNPAID = ("open", "partially_paid", "split")
WAITING_TENDER = ("pending", "uncertain", "verified")


@router.get("/front-office/board")
async def front_office_board(
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not (ctx.can("ORD", "view") or ctx.can("KDS", "view")):
        raise AppError(403, "PERMISSION_DENIED", "This account has no work in the front office.")
    oid = target_outlet_id(ctx, {})
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    now = datetime.now(timezone.utc)

    board: dict[str, Any] = {
        "outlet": {
            "id": str(outlet.id),
            "code": outlet.code,
            "name": outlet.name,
            "name_km": outlet.name_km,
            "address": outlet.address,
            "phone": outlet.phone,
            "counter_service_policy": outlet.counter_service_policy,
            "table_service_policy": outlet.table_service_policy,
        },
        "business_date": compute_trading_date(now, outlet.zone, outlet.trading_cutoff).isoformat(),
        "server_time": now.isoformat(),
        "khr_rate": await _khr_rate(db, ctx, outlet),
        "tables": [],
        "orders": [],
        "stations": [
            {"id": str(s.id), "code": s.code, "name": s.name, "name_km": s.name_km}
            for s in (
                await db.execute(select(Station).where(Station.outlet_id == oid, Station.active.is_(True)).order_by(Station.code))
            ).scalars()
        ],
        "shifts": await _open_shifts(db, oid) if ctx.can("FIN", "view") else [],
    }
    if ctx.can("FLR", "view"):
        board["tables"] = await _tables(db, oid)
    if ctx.can("ORD", "view"):
        board["orders"] = await _orders(db, oid, ctx.can_view_bills)
    return ok(board)


async def _khr_rate(db: AsyncSession, ctx: CurrentUserContext, outlet: Outlet) -> float | None:
    """The same published rate that a riel payment is converted with."""
    try:
        return float((await _resolve_fx_conversion(db, ctx.tenant_id, "KHR", outlet.base_currency))[1])
    except AppError:
        return None


async def _open_shifts(db: AsyncSession, oid: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(Shift, Terminal.terminal_code, User.full_name)
            .join(Terminal, Terminal.id == Shift.terminal_id)
            .join(User, User.id == Shift.cashier_id)
            .where(Shift.outlet_id == oid, Shift.status.in_(["open", "counted"]))
            .order_by(Shift.opened_at)
        )
    ).all()
    return [
        {
            "id": str(s.id),
            "doc_no": s.doc_no,
            "status": s.status,
            "currency": s.currency,
            "float_amount": float(s.float_amount),
            "opened_at": s.opened_at.isoformat(),
            "terminal_id": str(s.terminal_id),
            "terminal_code": terminal,
            "cashier_id": str(s.cashier_id),
            "cashier_name": cashier,
        }
        for s, terminal, cashier in rows
    ]


async def _tables(db: AsyncSession, oid: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(DiningTable, Area, TableSession, User.full_name)
            .join(Area, Area.id == DiningTable.area_id)
            .outerjoin(TableSession, and_(TableSession.table_id == DiningTable.id, TableSession.status == "open"))
            .outerjoin(User, User.id == TableSession.server_id)
            .where(Area.outlet_id == oid, Area.active.is_(True))
            .order_by(Area.display_order, Area.name, DiningTable.label)
        )
    ).all()
    return [
        {
            "id": str(t.id),
            "label": t.label,
            "seats": t.seats,
            "active": t.active,
            "area": {"id": str(a.id), "name": a.name, "name_km": a.name_km},
            "session": {
                "id": str(s.id),
                "guests": s.guests,
                "opened_at": s.opened_at.isoformat(),
                "server_name": server,
            }
            if s
            else None,
        }
        for t, a, s, server in rows
    ]


async def _orders(db: AsyncSession, oid: uuid.UUID, show_bills: bool) -> list[dict[str, Any]]:
    """Orders with items that still need something: sending, preparing, handing over or paying."""
    has_items = exists().where(OrderLine.order_id == Order.id, OrderLine.line_state != "voided")
    unpaid = exists().where(Check.order_id == Order.id, Check.parent_id.is_(None), Check.status.in_(UNPAID))
    # The newest ones when there are too many, then shown oldest first
    orders = (
        await db.execute(
            select(Order)
            .where(Order.outlet_id == oid, has_items, or_(Order.status.in_(["open", "submitted"]), and_(Order.status == "fulfilled", unpaid)))
            .order_by(Order.created_at.desc())
            .limit(MAX_ORDERS)
        )
    ).scalars().all()[::-1]
    if not orders:
        return []
    ids = [o.id for o in orders]

    lines: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for row in (
        await db.execute(
            select(OrderLine, Variant, MenuItem)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(MenuItem, MenuItem.id == Variant.item_id)
            .where(OrderLine.order_id.in_(ids), OrderLine.line_state != "voided")
            .order_by(OrderLine.created_at)
        )
    ).all():
        lines[row[0].order_id].append(row)

    # A meal deal has one ticket item per station, so a line can have several states at once
    states: dict[uuid.UUID, set[str]] = defaultdict(set)
    for line_id, state, ticket_status in (
        await db.execute(
            select(TicketItem.line_id, TicketItem.state_code, Ticket.status)
            .join(Ticket, Ticket.id == TicketItem.ticket_id)
            .where(Ticket.order_id.in_(ids), TicketItem.state_code.notin_(["cancelled", "disposed"]))
        )
    ).all():
        states[line_id].add("served" if ticket_status == "handed_over" else state)

    seats: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for alloc_id, line_id, seat_no, quantity in (
        await db.execute(
            select(SeatAllocation.id, SeatAllocation.line_id, SeatAllocation.seat_no, SeatAllocation.quantity)
            .join(OrderLine, OrderLine.id == SeatAllocation.line_id)
            .where(OrderLine.order_id.in_(ids))
            .order_by(SeatAllocation.seat_no)
        )
    ).all():
        seats[line_id].append({"id": str(alloc_id), "seat_no": seat_no, "quantity": float(quantity)})

    table_of = {
        session_id: (str(table_id), label)
        for session_id, table_id, label in (
            await db.execute(
                select(TableSession.id, DiningTable.id, DiningTable.label)
                .join(DiningTable, DiningTable.id == TableSession.table_id)
                .where(TableSession.id.in_([o.session_id for o in orders if o.session_id]))
            )
        ).all()
    }
    checks = await _check_summaries(db, ids) if show_bills else {}

    out = []
    for o in orders:
        table_id, table_label = table_of.get(o.session_id, (None, None))
        out.append(
            {
                "id": str(o.id),
                "doc_no": o.doc_no,
                "status": o.status,
                "send_revision": o.send_revision,
                "channel": o.channel,
                "service_policy": o.service_policy,
                "pickup_no": o.pickup_no,
                "guest_note": o.guest_note,
                "created_at": o.created_at.isoformat(),
                "session_id": str(o.session_id) if o.session_id else None,
                "table_id": table_id,
                "table_label": table_label,
                "check": checks.get(o.id),
                "lines": [
                    {
                        "id": str(line.id),
                        "variant_id": str(line.variant_id),
                        "label_en": item.label_en,
                        "label_km": item.label_km,
                        "size_code": variant.size_code,
                        "quantity": float(line.quantity),
                        "options": [
                            {"label_en": x.get("label_en"), "label_km": x.get("label_km")}
                            for x in (line.option_snapshot or {}).get("options", [])
                        ],
                        "note": line.note,
                        "dietary_flagged": line.dietary_flagged,
                        "is_comp": line.is_comp,
                        "seats": seats.get(line.id, []),
                        "state": _line_state(line, states.get(line.id, set())),
                        **({"amount": _line_amount(line)} if show_bills else {}),
                    }
                    for line, variant, item in lines[o.id]
                ],
            }
        )
    return out


def _line_state(line: OrderLine, found: set[str]) -> str:
    if line.sent_revision < line.revision:
        return "unsent"
    for state in ("preparing", "queued", "ready"):
        if state in found:
            # Half ready is still being prepared
            return "preparing" if state == "queued" and found & {"ready", "served"} else state
    return "served" if found else "cancelled"


def _line_amount(line: OrderLine) -> float:
    options = sum(float(o.get("price_delta") or 0) * float(o.get("quantity") or 1) for o in (line.option_snapshot or {}).get("options", []))
    return 0.0 if line.is_comp else round((float(line.unit_price) + options) * float(line.billable_qty), 2)


async def _check_summaries(db: AsyncSession, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """The bill of each order. For a split bill the open amount is what its shares still owe."""
    rows = (await db.execute(select(Check).where(Check.order_id.in_(order_ids)).order_by(Check.created_at))).scalars().all()
    waiting = set(
        (await db.execute(select(Tender.check_id).where(Tender.check_id.in_([c.id for c in rows]), Tender.status.in_(WAITING_TENDER)))).scalars()
    )
    shares: dict[uuid.UUID, list[Check]] = defaultdict(list)
    for c in rows:
        # The shares of a reversed split stay on record but no longer count
        if c.parent_id:
            shares[c.parent_id].append(c)
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for c in rows:
        if c.parent_id:
            continue
        parts = [s for s in shares[c.id] if s.status in {"open", "partially_paid", "settled"}] if c.status == "split" else [c]
        out[c.order_id] = {
            "id": str(c.id),
            "status": c.status,
            "currency": c.currency,
            "discount": float(c.discount),
            "total": float(c.total),
            "paid": float(sum(s.paid_total for s in parts)),
            "balance": float(sum(s.balance_due for s in parts)),
            "awaiting_confirmation": any(s.id in waiting for s in parts),
        }
    return out
