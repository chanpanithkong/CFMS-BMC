from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Header, Query
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import (
    apply_outlet_scope,
    check_row_version,
    entity_history_response,
    paginate_query,
    target_outlet_id,
)
from app.core.database import get_db
from app.core.deps import CurrentUserContext, require_permission
from app.core.exceptions import AppError
from app.models.bil_pay_fin import Check
from app.models.flr_ord_kds import (
    Area,
    DiningTable,
    Handoff,
    LineOption,
    Order,
    OrderLine,
    Remake,
    SeatAllocation,
    Station,
    TableSession,
    Ticket,
    TicketItem,
)
from app.models.iam_mnu_prc import MenuItem, ModifierGroup, Option, Outlet, Terminal, Variant
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Customer, PickupQueue, UsageEvent, Waste
from app.schemas.common import ok, serialize_model
from app.services.common import (
    check_idempotency,
    compute_trading_date,
    next_document_number,
    q_money,
    q_qty,
    record_audit_event,
    save_idempotency,
)
from app.services.floor_map import read_place
from app.services.sold_out import is_sold_out
from app.services.pos_engine import (
    close_order_if_complete,
    recalculate_check,
    resolve_active_recipe,
    resolve_effective_variant_price,
    start_ticket_item_and_issue_recipe,
    submit_order_to_stations,
    validate_and_resolve_options,
    validate_item_channel_availability,
)

router = APIRouter(tags=["M04 Floor, M05 Orders & M06 KDS"])


# ─── Shared rules ──────────────────────────────────────────────────────────

def _require_seat(value: Any) -> int:
    seat = int(value)
    if seat < 1:
        raise AppError(422, "INVALID_SEAT", "Seat numbers start at 1.")
    return seat


async def _check_seat_cap(db: AsyncSession, line: OrderLine, quantity: Decimal, exclude_id: uuid.UUID | None = None) -> None:
    """FR-033: the seats of one line never add up to more than was ordered."""
    if quantity <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Seat quantity must be positive.")
    rows = (await db.execute(select(SeatAllocation).where(SeatAllocation.line_id == line.id))).scalars().all()
    others = sum((Decimal(str(r.quantity)) for r in rows if r.id != exclude_id), Decimal("0"))
    if others + quantity > Decimal(str(line.billable_qty)):
        raise AppError(422, "OVER_ALLOCATED_SEAT_QTY", "Seat allocation exceeds billable line quantity (FR-033).")


async def _require_unsettled_bill(db: AsyncSession, order_id: uuid.UUID) -> Check | None:
    """Items can change only while the order's bill is open; otherwise food would leave the kitchen unbilled."""
    chk = (await db.execute(select(Check).where(Check.order_id == order_id, Check.parent_id.is_(None)))).scalars().first()
    if chk and chk.status == "split":
        raise AppError(409, "CHECK_SPLIT", "The bill is split; reverse the split before changing items.")
    if chk and chk.status in {"settled", "closed"}:
        raise AppError(409, "CLOSED_CHECK_IMMUTABLE", "The bill is already paid; open a new order or process an approved refund (TS-086).")
    return chk


def _require_not_overpaid(chk: Check) -> None:
    if Decimal(str(chk.paid_total)) > Decimal(str(chk.total)):
        raise AppError(409, "PAID_PORTION_PROTECTED", "This change would bring the bill below what the guest already paid; refund first (FR-060).")


def _require_unsent_line(line: OrderLine) -> None:
    if line.line_state == "voided" or line.sent_revision > 0:
        raise AppError(409, "LINE_ALREADY_SENT", "This item was already sent; amend the line so the station acknowledges the change (FR-038).")


def _option_snapshot(option: Option, quantity: Decimal | int = 1) -> dict[str, Any]:
    return {
        "option_id": str(option.id),
        "option_code": option.option_code,
        "label_en": option.label_en,
        "label_km": option.label_km,
        "price_delta": float(option.price_delta),
        "quantity": float(quantity),
        "ingredient_delta": option.ingredient_delta or {},
    }


async def _sync_line_options(db: AsyncSession, line: OrderLine) -> None:
    """Keep the priced option snapshot equal to the option rows, then reprice the open bill."""
    rows = (await db.execute(select(LineOption).where(LineOption.line_id == line.id).order_by(LineOption.created_at.asc()))).scalars().all()
    snaps = []
    for row in rows:
        option = (await db.execute(select(Option).where(Option.id == row.option_id))).scalar_one()
        snaps.append({**_option_snapshot(option, row.quantity), "price_delta": float(row.price_delta)})
    line.option_snapshot = {"options": snaps}
    line.revision += 1
    line.row_version += 1
    await db.flush()
    chk = await _require_unsettled_bill(db, line.order_id)
    if chk:
        await recalculate_check(db, chk)


async def _record_disposal_loss(db: AsyncSession, ctx: CurrentUserContext, item: TicketItem, reason: str) -> None:
    """FR-097: the loss of a started item is recorded without issuing its ingredients again."""
    ticket = (await db.execute(select(Ticket).where(Ticket.id == item.ticket_id))).scalar_one()
    usages = (await db.execute(select(UsageEvent).where(UsageEvent.ticket_item_id == item.id))).scalars().all()
    for u in usages:
        db.add(
            Waste(
                tenant_id=ctx.tenant_id,
                outlet_id=ticket.outlet_id,
                created_by=ctx.user.id,
                lot_id=u.lot_id,
                ticket_item_id=item.id,
                quantity=u.quantity,
                reason_code=reason,
                already_issued=True,
                approved_by=ctx.user.id,
                cost_amount=q_money(Decimal(str(u.quantity)) * Decimal(str(u.unit_cost)), "0.0001"),
            )
        )


async def _refresh_ticket_state(db: AsyncSession, ticket_id: uuid.UUID) -> None:
    """Derive the ticket from its items: all gone -> cancelled, all finished -> ready; then update the pickup board."""
    now = datetime.now(timezone.utc)
    ticket = (await db.execute(select(Ticket).where(Ticket.id == ticket_id))).scalar_one()
    items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id == ticket.id))).scalars().all()
    active = [i for i in items if i.state_code not in {"cancelled", "disposed"}]
    if ticket.status not in {"handed_over", "cancelled"}:
        if not active:
            ticket.status = "cancelled"
            ticket.row_version += 1
        elif all(i.state_code == "ready" for i in active) and ticket.status != "ready":
            ticket.status = "ready"
            ticket.ready_at = now
            ticket.row_version += 1
    await db.flush()
    tickets = (await db.execute(select(Ticket).where(Ticket.order_id == ticket.order_id, Ticket.status != "cancelled"))).scalars().all()
    if tickets and all(t.status in {"ready", "handed_over"} for t in tickets):
        pq = (await db.execute(select(PickupQueue).where(PickupQueue.order_id == ticket.order_id))).scalar_one_or_none()
        if pq and pq.state == "preparing":
            pq.state = "ready"
            pq.ready_at = now


def _mask_issue_cost(result: dict[str, Any], ctx: CurrentUserContext) -> dict[str, Any]:
    """SEC-06: stations see what was issued, not what it cost."""
    if ctx.can_view_cost:
        return result
    masked = {k: v for k, v in result.items() if k != "total_cogs"}
    masked["issues"] = [{k: v for k, v in i.items() if k not in {"unit_cost", "cost"}} for i in result.get("issues", [])]
    return masked


def _serialize_order(order: Order, ctx: CurrentUserContext) -> dict[str, Any]:
    d = serialize_model(order)
    if not ctx.can_view_delivery_pii:
        d["delivery_meta"] = {}
    if not ctx.can_view_bills:
        d.pop("customer_id", None)
    return d


def _serialize_line(line: OrderLine, ctx: CurrentUserContext) -> dict[str, Any]:
    d = serialize_model(line)
    if not ctx.can_view_bills:
        d.pop("unit_price", None)
    return d


# ─── M04 Areas (API-FLR-001..006) ──────────────────────────────────────────

@router.get("/areas")
async def list_areas(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    outlet_id: str | None = None,
    active: bool | None = None,
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Area), Area, ctx, outlet_id).order_by(Area.display_order.asc())
    if active is not None:
        stmt = stmt.where(Area.active.is_(active))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/areas", status_code=201)
async def create_area(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, payload)
    a = Area(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        name=str(payload["name"]),
        name_km=str(payload.get("name_km") or payload["name"]),
        display_order=int(payload.get("display_order", 1)),
        active=bool(payload.get("active", True)),
    )
    db.add(a)
    await db.commit()
    return ok(serialize_model(a))


@router.get("/areas/{area_id}")
async def get_area(
    area_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:V")),
    db: AsyncSession = Depends(get_db),
):
    a = (await db.execute(select(Area).where(Area.id == area_id, Area.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not a:
        raise AppError(404, "NOT_FOUND", "Area not found.")
    tables = (await db.execute(select(DiningTable).where(DiningTable.area_id == a.id).order_by(DiningTable.label.asc()))).scalars().all()
    d = serialize_model(a)
    d["tables"] = [serialize_model(t) for t in tables]
    return ok(d)


@router.patch("/areas/{area_id}")
async def update_area(
    area_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:U")),
    db: AsyncSession = Depends(get_db),
):
    """FR-028 / AC-028: Retire an empty area without removing table history."""
    a = (await db.execute(select(Area).where(Area.id == area_id, Area.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not a:
        raise AppError(404, "NOT_FOUND", "Area not found.")
    check_row_version(a, payload)
    if payload.get("active") is False:
        tables = (await db.execute(select(DiningTable).where(DiningTable.area_id == a.id))).scalars().all()
        tids = [t.id for t in tables]
        if tids:
            open_sess = (
                await db.execute(select(TableSession).where(TableSession.table_id.in_(tids), TableSession.status.in_(["open", "settled"])))
            ).scalars().first()
            if open_sess:
                raise AppError(409, "AREA_NOT_EMPTY", "Cannot retire an area while dining tables have open sessions (FR-028).")
    for f in ("name", "name_km", "display_order", "active"):
        if f in payload and payload[f] is not None:
            setattr(a, f, payload[f])
    a.row_version += 1
    await db.commit()
    return ok(serialize_model(a))


@router.post("/areas/{area_id}/activate")
async def activate_area(
    area_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:M")),
    db: AsyncSession = Depends(get_db),
):
    a = (await db.execute(select(Area).where(Area.id == area_id, Area.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not a:
        raise AppError(404, "NOT_FOUND", "Area not found.")
    a.active = bool(payload.get("active", True))
    a.row_version += 1
    await db.commit()
    return ok(serialize_model(a))


@router.put("/areas/{area_id}/map")
async def arrange_area(
    area_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:U")),
    db: AsyncSession = Depends(get_db),
):
    """Saves where the tables of one area stand: `places` holds one place for each table id."""
    a = (
        await db.execute(select(Area).where(Area.id == area_id, Area.tenant_id == ctx.tenant_id, Area.outlet_id.in_(ctx.scope_outlet_ids)))
    ).scalar_one_or_none()
    if not a:
        raise AppError(404, "NOT_FOUND", "Area not found.")
    places = payload.get("places")
    if not isinstance(places, dict) or not places:
        raise AppError(422, "INVALID_PLACE", "Send a place for each table.")
    tables = {str(t.id): t for t in (await db.execute(select(DiningTable).where(DiningTable.area_id == a.id))).scalars()}
    for table_id, value in places.items():
        table, place = tables.get(table_id), read_place(value)
        if table is None:
            raise AppError(409, "TABLE_NOT_IN_AREA", "The tables of this area have changed. Open the map again.")
        if place is None:
            raise AppError(422, "INVALID_PLACE", f"The place of table {table.label} is not inside the room.")
        if table.map_position != place:
            table.map_position = place
            table.row_version += 1
    await db.commit()
    return ok({"placed": len(places)})


@router.get("/areas/{area_id}/history")
async def area_history(
    area_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.areas:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, area_id)


# ─── M04 Dining Tables (API-FLR-007..013) ──────────────────────────────────

@router.get("/dining-tables")
async def list_dining_tables(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    area_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:V")),
    db: AsyncSession = Depends(get_db),
):
    """FR-027 / AC-027: Filter dining tables by outlet and service area, enriched with live open session."""
    stmt = apply_outlet_scope(select(DiningTable), DiningTable, ctx, outlet_id).order_by(DiningTable.label.asc())
    if area_id:
        stmt = stmt.where(DiningTable.area_id == area_id)
    res = await paginate_query(db, stmt, page, page_size)
    tids = [uuid.UUID(item["id"]) for item in res["items"]]
    if tids:
        open_sessions = (
            await db.execute(select(TableSession).where(TableSession.table_id.in_(tids), TableSession.status == "open"))
        ).scalars().all()
        by_tid = {str(s.table_id): serialize_model(s) for s in open_sessions}
        for item in res["items"]:
            item["active_session"] = by_tid.get(item["id"])
    return res


@router.post("/dining-tables", status_code=201)
async def create_dining_table(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:C")),
    db: AsyncSession = Depends(get_db),
):
    aid = uuid.UUID(str(payload["area_id"]))
    area = (await db.execute(select(Area).where(Area.id == aid, Area.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not area:
        raise AppError(404, "AREA_NOT_FOUND", "Area not found.")
    dt = DiningTable(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        area_id=aid,
        outlet_id=area.outlet_id,
        label=str(payload["label"]).strip().upper(),
        seats=int(payload.get("seats", 4)),
        map_position=payload.get("map_position") or {"x": 100, "y": 100},
        active=bool(payload.get("active", True)),
    )
    db.add(dt)
    await db.commit()
    return ok(serialize_model(dt))


@router.get("/dining-tables/{table_id}")
async def get_dining_table(
    table_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:V")),
    db: AsyncSession = Depends(get_db),
):
    dt = (await db.execute(select(DiningTable).where(DiningTable.id == table_id, DiningTable.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dt:
        raise AppError(404, "NOT_FOUND", "Dining table not found.")
    open_sess = (
        await db.execute(select(TableSession).where(TableSession.table_id == dt.id, TableSession.status == "open"))
    ).scalar_one_or_none()
    d = serialize_model(dt)
    d["active_session"] = serialize_model(open_sess) if open_sess else None
    return ok(d)


@router.patch("/dining-tables/{table_id}")
async def update_dining_table(
    table_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:U")),
    db: AsyncSession = Depends(get_db),
):
    dt = (await db.execute(select(DiningTable).where(DiningTable.id == table_id, DiningTable.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dt:
        raise AppError(404, "NOT_FOUND", "Dining table not found.")
    check_row_version(dt, payload)
    for f in ("label", "seats", "map_position", "active"):
        if f in payload and payload[f] is not None:
            setattr(dt, f, payload[f])
    dt.row_version += 1
    await db.commit()
    return ok(serialize_model(dt))


@router.post("/dining-tables/{table_id}/seat")
async def seat_dining_table(
    table_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-029, FR-030, TS-014, TS-065:
    - Serialize opening a table session across serving devices via row lock on DiningTable.
    - If already open, return existing active session (or 409 with existing session details if strict).
    - Warn before seating more guests than configured capacity unless capacity_warning_ack=True.
    """
    dt = (
        await db.execute(
            select(DiningTable)
            .where(DiningTable.id == table_id, DiningTable.tenant_id == ctx.tenant_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not dt:
        raise AppError(404, "NOT_FOUND", "Dining table not found.")

    existing = (
        await db.execute(
            select(TableSession)
            .where(TableSession.table_id == dt.id, TableSession.status == "open")
            .order_by(TableSession.opened_at.desc())
        )
    ).scalars().first()
    if existing is not None:
        d = serialize_model(existing)
        d["already_open"] = True
        return ok(d)

    if not dt.active:
        raise AppError(409, "TABLE_INACTIVE", f"Table {dt.label} is not in service.")
    guests = int(payload.get("guests", 2))
    if guests < 1:
        raise AppError(422, "INVALID_GUESTS", "A party needs at least one guest.")
    ack = bool(payload.get("capacity_warning_ack") or payload.get("acknowledge_over_capacity"))
    if guests > dt.seats and not ack:
        raise AppError(
            409,
            "CAPACITY_WARNING_ACK_REQUIRED",
            f"Party of {guests} exceeds configured capacity of {dt.seats} seats on {dt.label}; pass capacity_warning_ack=true to confirm (FR-030 / AC-030).",
            details={"seats": dt.seats, "guests": guests},
        )

    area = (await db.execute(select(Area).where(Area.id == dt.area_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == area.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "SES")
    sess = TableSession(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        doc_no=doc_no,
        status="open",
        table_id=dt.id,
        server_id=uuid.UUID(str(payload["server_id"])) if payload.get("server_id") else ctx.user.id,
        guests=guests,
        opened_at=datetime.now(timezone.utc),
        origin_area_id=area.id,
        capacity_warning_ack=ack,
    )
    db.add(sess)
    try:
        await db.flush()
    except IntegrityError:
        # Another device seated this table a moment earlier: hand back its session (FR-029).
        await db.rollback()
        d = serialize_model((await db.execute(select(TableSession).where(TableSession.table_id == table_id, TableSession.status == "open"))).scalar_one())
        d["already_open"] = True
        return ok(d)
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TABLE_SEATED", str(sess.id), serialize_model(sess), outlet_id=outlet.id)
    await db.commit()
    d = serialize_model(sess)
    d["already_open"] = False
    return ok(d)


@router.post("/dining-tables/{table_id}/release")
async def release_dining_table(
    table_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"table_release:{table_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    dt = (await db.execute(select(DiningTable).where(DiningTable.id == table_id, DiningTable.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dt:
        raise AppError(404, "NOT_FOUND", "Dining table not found.")
    sess = (
        await db.execute(select(TableSession).where(TableSession.table_id == dt.id, TableSession.status.in_(["open", "settled"])))
    ).scalars().first()
    if sess:
        orders = (await db.execute(select(Order).where(Order.session_id == sess.id, Order.status != "cancelled"))).scalars().all()
        order_ids = [o.id for o in orders]
        in_production = (
            await db.execute(
                select(Ticket.id).where(Ticket.order_id.in_(order_ids), Ticket.status.in_(["queued", "acknowledged", "preparing"])).limit(1)
            )
        ).first()
        if in_production:
            raise AppError(409, "PREPARATION_IN_PROGRESS", "Items for this table are still being prepared.")
        for o in orders:
            chks = (await db.execute(select(Check).where(Check.order_id == o.id))).scalars().all()
            for c in chks:
                if c.status not in {"settled", "closed", "split"} and Decimal(str(c.balance_due)) > Decimal("0"):
                    raise AppError(409, "UNPAID_CHECK_REMAINS", "Cannot release dining table while an unpaid check balance remains (FR-056).")
        sess.status = "closed"
        sess.closed_at = datetime.now(timezone.utc)
        sess.row_version += 1

    res = ok(serialize_model(dt))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"table_release:{table_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/dining-tables/{table_id}/history")
async def dining_table_history(
    table_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.dining_tables:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, table_id)


# ─── M04 Table Sessions (API-FLR-014..020) ─────────────────────────────────

@router.get("/table-sessions")
async def list_table_sessions(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(TableSession), TableSession, ctx, outlet_id).order_by(TableSession.opened_at.desc())
    if status:
        stmt = stmt.where(TableSession.status == status)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/table-sessions", status_code=201)
async def create_table_session(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:C")),
    db: AsyncSession = Depends(get_db),
):
    return await seat_dining_table(uuid.UUID(str(payload["table_id"])), payload, ctx, db)


@router.get("/table-sessions/{session_id}")
async def get_table_session(
    session_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:V")),
    db: AsyncSession = Depends(get_db),
):
    sess = (await db.execute(select(TableSession).where(TableSession.id == session_id, TableSession.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sess:
        raise AppError(404, "NOT_FOUND", "Table session not found.")
    return ok(serialize_model(sess))


@router.patch("/table-sessions/{session_id}")
async def update_table_session(
    session_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:U")),
    db: AsyncSession = Depends(get_db),
):
    sess = (await db.execute(select(TableSession).where(TableSession.id == session_id, TableSession.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sess:
        raise AppError(404, "NOT_FOUND", "Table session not found.")
    check_row_version(sess, payload)
    if "guests" in payload and payload["guests"] is not None:
        if int(payload["guests"]) < 1:
            raise AppError(422, "INVALID_GUESTS", "A party needs at least one guest.")
        sess.guests = int(payload["guests"])
    sess.row_version += 1
    await db.commit()
    return ok(serialize_model(sess))


@router.post("/table-sessions/{session_id}/move")
async def move_table_session(
    session_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-031 / AC-031 / TS-015: Transfer open party to free table without reissuing sent food."""
    sess = (await db.execute(select(TableSession).where(TableSession.id == session_id, TableSession.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sess or sess.status != "open":
        raise AppError(409, "INVALID_STATE", "Only an open table session can be moved.")
    check_row_version(sess, payload)

    target_tid = uuid.UUID(str(payload["target_table_id"]))
    target_dt = (
        await db.execute(select(DiningTable).where(DiningTable.id == target_tid, DiningTable.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not target_dt:
        raise AppError(404, "TARGET_TABLE_NOT_FOUND", "Target dining table not found.")
    if target_dt.outlet_id != sess.outlet_id:
        raise AppError(409, "OUTLET_MISMATCH", "A party can only move to a table of the same outlet.")
    if not target_dt.active:
        raise AppError(409, "TABLE_INACTIVE", f"Table {target_dt.label} is not in service.")
    occupied = (
        await db.execute(select(TableSession).where(TableSession.table_id == target_dt.id, TableSession.status == "open"))
    ).scalars().first()
    if occupied:
        raise AppError(409, "TARGET_TABLE_OCCUPIED", "Target table already has an active open session (WF-03).")

    old_tid = str(sess.table_id)
    sess.table_id = target_dt.id
    sess.row_version += 1
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "TABLE_SESSION_MOVED",
        str(sess.id),
        {"from_table_id": old_tid, "to_table_id": str(target_dt.id)},
        outlet_id=sess.outlet_id,
    )
    await db.commit()
    return ok(serialize_model(sess))


@router.post("/table-sessions/{session_id}/merge")
async def merge_table_sessions(
    session_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-032 / AC-032: Combine compatible open sessions while preserving origin session references."""
    target_sess = (await db.execute(select(TableSession).where(TableSession.id == session_id, TableSession.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    source_id = uuid.UUID(str(payload["source_session_id"]))
    source_sess = (await db.execute(select(TableSession).where(TableSession.id == source_id, TableSession.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not target_sess or not source_sess:
        raise AppError(404, "NOT_FOUND", "Source or target table session not found.")
    if target_sess.status != "open" or source_sess.status != "open":
        raise AppError(409, "INVALID_STATE", "Both sessions must be open to merge (FR-032).")
    if target_sess.id == source_sess.id:
        raise AppError(422, "SAME_SESSION", "Choose two different table sessions to merge.")
    if target_sess.outlet_id != source_sess.outlet_id:
        raise AppError(409, "OUTLET_MISMATCH", "Cannot merge table sessions across different outlets.")

    # Move open orders from source_sess to target_sess without refiring sent tickets
    src_orders = (await db.execute(select(Order).where(Order.session_id == source_sess.id))).scalars().all()
    tgt_order_ids = (await db.execute(select(Order.id).where(Order.session_id == target_sess.id))).scalars().all()
    started_payment = (
        await db.execute(
            select(Check.id)
            .where(
                Check.order_id.in_([o.id for o in src_orders] + list(tgt_order_ids)),
                or_(Check.paid_total > 0, Check.status.in_(["split", "partially_paid", "settled"])),
            )
            .limit(1)
        )
    ).first()
    if started_payment:
        raise AppError(409, "PAID_PORTION_PROTECTED", "Only unpaid tables can be merged; a bill of one table is already paid or split (FR-032 / FR-060).")
    moved_allocations = (await db.execute(select(SeatAllocation).where(SeatAllocation.session_id == source_sess.id))).scalars().all()
    for sa in moved_allocations:
        sa.session_id = target_sess.id
        sa.seat_no += target_sess.guests
        sa.row_version += 1
    for o in src_orders:
        o.session_id = target_sess.id
        o.row_version += 1

    merged_list = list(target_sess.merged_session_ids or [])
    if str(source_sess.id) not in merged_list:
        merged_list.append(str(source_sess.id))
    target_sess.merged_session_ids = merged_list
    target_sess.prior_session_id = source_sess.id
    target_sess.guests += source_sess.guests
    target_sess.row_version += 1

    source_sess.status = "merged"
    source_sess.closed_at = datetime.now(timezone.utc)
    source_sess.row_version += 1

    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "TABLE_SESSIONS_MERGED",
        str(target_sess.id),
        {"target_session_id": str(target_sess.id), "merged_source_session_id": str(source_sess.id)},
        outlet_id=target_sess.outlet_id,
    )
    await db.commit()
    return ok(serialize_model(target_sess))


@router.get("/table-sessions/{session_id}/history")
async def table_session_history(
    session_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.table_sessions:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, session_id)


# ─── M04 Seat Allocations (API-FLR-021..026) ───────────────────────────────

@router.get("/seat-allocations")
async def list_seat_allocations(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    session_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(SeatAllocation).where(SeatAllocation.tenant_id == ctx.tenant_id).order_by(SeatAllocation.seat_no.asc())
    if session_id:
        stmt = stmt.where(SeatAllocation.session_id == session_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/seat-allocations", status_code=201)
async def create_seat_allocation(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:C")),
    db: AsyncSession = Depends(get_db),
):
    sid = uuid.UUID(str(payload["session_id"]))
    lid = uuid.UUID(str(payload["line_id"]))
    qty = q_qty(payload.get("quantity", 1))
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == lid, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "LINE_NOT_FOUND", "Order line not found.")
    sess = (await db.execute(select(TableSession).where(TableSession.id == sid))).scalar_one_or_none()
    line_order = (await db.execute(select(Order).where(Order.id == ol.order_id))).scalar_one()
    if not sess or line_order.session_id != sess.id:
        raise AppError(422, "SESSION_LINE_MISMATCH", "The order line does not belong to this table session.")
    _require_seat(payload["seat_no"])
    await _check_seat_cap(db, ol, qty)

    sa = SeatAllocation(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        session_id=sid,
        line_id=lid,
        seat_no=int(payload["seat_no"]),
        quantity=qty,
    )
    db.add(sa)
    await db.commit()
    return ok(serialize_model(sa))


@router.get("/seat-allocations/{alloc_id}")
async def get_seat_allocation(
    alloc_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:V")),
    db: AsyncSession = Depends(get_db),
):
    sa = (await db.execute(select(SeatAllocation).where(SeatAllocation.id == alloc_id, SeatAllocation.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sa:
        raise AppError(404, "NOT_FOUND", "Seat allocation not found.")
    return ok(serialize_model(sa))


@router.patch("/seat-allocations/{alloc_id}")
async def update_seat_allocation(
    alloc_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:U")),
    db: AsyncSession = Depends(get_db),
):
    sa = (await db.execute(select(SeatAllocation).where(SeatAllocation.id == alloc_id, SeatAllocation.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sa:
        raise AppError(404, "NOT_FOUND", "Seat allocation not found.")
    check_row_version(sa, payload)
    if "seat_no" in payload and payload["seat_no"] is not None:
        sa.seat_no = _require_seat(payload["seat_no"])
    if "quantity" in payload and payload["quantity"] is not None:
        ol = (await db.execute(select(OrderLine).where(OrderLine.id == sa.line_id))).scalar_one()
        await _check_seat_cap(db, ol, q_qty(payload["quantity"]), exclude_id=sa.id)
        sa.quantity = q_qty(payload["quantity"])
    sa.row_version += 1
    await db.commit()
    return ok(serialize_model(sa))


@router.post("/seat-allocations/{alloc_id}/assign")
async def assign_seat_allocation(
    alloc_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-033 / AC-033 / TS-016: Move partial or full quantity of an item to another guest seat."""
    sa = (await db.execute(select(SeatAllocation).where(SeatAllocation.id == alloc_id, SeatAllocation.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sa:
        raise AppError(404, "NOT_FOUND", "Seat allocation not found.")
    target_seat = _require_seat(payload["seat_no"])
    move_qty = q_qty(payload.get("quantity", sa.quantity))
    if move_qty <= Decimal("0") or move_qty > Decimal(str(sa.quantity)):
        raise AppError(422, "INVALID_QUANTITY", "Move quantity must be positive and <= current seat quantity.")

    if move_qty == Decimal(str(sa.quantity)):
        sa.seat_no = target_seat
        sa.row_version += 1
        await db.commit()
        return ok(serialize_model(sa))

    sa.quantity = q_qty(Decimal(str(sa.quantity)) - move_qty)
    sa.row_version += 1
    new_sa = SeatAllocation(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        session_id=sa.session_id,
        line_id=sa.line_id,
        seat_no=target_seat,
        quantity=move_qty,
    )
    db.add(new_sa)
    await db.commit()
    return ok({"source": serialize_model(sa), "assigned": serialize_model(new_sa)})


@router.get("/seat-allocations/{alloc_id}/history")
async def seat_allocation_history(
    alloc_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("flr.seat_allocations:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, alloc_id)


# ─── M05 Orders (API-ORD-001..006) ─────────────────────────────────────────

@router.get("/orders")
async def list_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    channel: str | None = None,
    outlet_id: str | None = None,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Order), Order, ctx, outlet_id).order_by(Order.created_at.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    if channel:
        stmt = stmt.where(Order.channel == channel)
    if q:
        stmt = stmt.where((Order.doc_no.ilike(f"%{q}%")) | (Order.pickup_no.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size, serializer=lambda o: _serialize_order(o, ctx))


@router.post("/orders/open")
async def open_order(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-ORD-005 / FR-001 / FR-035:
    - Dine-in requires active table session_id; takeaway generates outlet-local pickup code (A018...); delivery validates delivery_meta.
    - Computes outlet trading business_date using outlet zone & trading_cutoff (04:00).
    - Automatically creates linked open Check.
    """
    cached = await check_idempotency(db, ctx.tenant_id, "order_open", idempotency_key, payload)
    if cached is not None:
        return cached

    oid = target_outlet_id(ctx, payload)
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()

    tid: uuid.UUID
    if payload.get("terminal_id"):
        tid = uuid.UUID(str(payload["terminal_id"]))
        term = (await db.execute(select(Terminal).where(Terminal.id == tid, Terminal.tenant_id == ctx.tenant_id))).scalar_one_or_none()
        if not term or not term.enabled or term.revoked_at is not None or term.outlet_id != outlet.id:
            raise AppError(403, "TERMINAL_OUTLET_MISMATCH", "Terminal is disabled or paired to a different outlet (FR-003 / FR-004).")
    else:
        term = (
            await db.execute(select(Terminal).where(Terminal.outlet_id == outlet.id, Terminal.enabled.is_(True)))
        ).scalars().first()
        if not term:
            raise AppError(409, "NO_ACTIVE_TERMINAL", "Outlet has no paired active terminal.")
        tid = term.id

    channel = str(payload.get("channel") or "takeaway")
    if channel not in {"dine_in", "takeaway", "delivery"}:
        raise AppError(422, "INVALID_CHANNEL", "Channel must be dine_in, takeaway or delivery (FR-035).")
    if payload.get("customer_id"):
        cust = (await db.execute(select(Customer).where(Customer.id == uuid.UUID(str(payload["customer_id"]))))).scalar_one_or_none()
        if not cust or cust.merged_to is not None:
            raise AppError(422, "CUSTOMER_NOT_AVAILABLE", "Customer profile is missing or was merged into another one.")
    session_uuid: uuid.UUID | None = None
    pickup_no: str | None = None

    if channel == "dine_in":
        if not payload.get("session_id"):
            raise AppError(422, "TABLE_SESSION_REQUIRED", "Dine-in orders require an active table session_id (FR-035).")
        session_uuid = uuid.UUID(str(payload["session_id"]))
        sess = (await db.execute(select(TableSession).where(TableSession.id == session_uuid, TableSession.status == "open"))).scalar_one_or_none()
        if not sess or sess.outlet_id != outlet.id:
            raise AppError(409, "SESSION_NOT_OPEN", "Referenced table session is not open at this outlet.")
    elif channel == "delivery":
        dmeta = payload.get("delivery_meta") or {}
        if not dmeta.get("address") and not payload.get("external_ref"):
            raise AppError(422, "DELIVERY_DETAILS_REQUIRED", "Delivery orders require delivery_meta.address or external_ref (FR-035).")

    # The server clock decides the trading date; a tablet with a wrong clock must not move a sale to another day.
    bdate = compute_trading_date(datetime.now(timezone.utc), outlet.zone, outlet.trading_cutoff)

    if channel in {"takeaway", "delivery"} and not pickup_no:
        pickup_no = await next_document_number(
            db,
            ctx.tenant_id,
            outlet.code,
            "PICKUP",
            period_key=bdate.isoformat(),
            custom_format="pickup",
        )

    # Prepay or postpay is an outlet setting, not something a till can choose (FR-043).
    service_policy = str(outlet.table_service_policy if channel == "dine_in" else outlet.counter_service_policy)
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "ORD", period_key=str(bdate.year))

    order = Order(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        doc_no=doc_no,
        status="open",
        terminal_id=tid,
        session_id=session_uuid,
        channel=channel,
        pickup_no=pickup_no,
        business_date=bdate,
        customer_id=uuid.UUID(str(payload["customer_id"])) if payload.get("customer_id") else None,
        order_version=1,
        service_policy=service_policy,
        send_revision=0,
        guest_note=payload.get("guest_note"),
        delivery_meta=payload.get("delivery_meta") or {},
    )
    db.add(order)
    await db.flush()

    chk_no = await next_document_number(db, ctx.tenant_id, outlet.code, "CHK", period_key=str(bdate.year))
    chk = Check(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        doc_no=chk_no,
        status="open",
        order_id=order.id,
        currency=outlet.base_currency,
    )
    db.add(chk)
    await db.flush()

    d = serialize_model(order)
    d["check"] = serialize_model(chk)
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "order_open", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/orders/{order_id}")
async def get_order(
    order_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:V")),
    db: AsyncSession = Depends(get_db),
):
    order = (await db.execute(select(Order).where(Order.id == order_id, Order.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not order:
        raise AppError(404, "NOT_FOUND", "Order not found.")
    if order.outlet_id not in ctx.authorized_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Order belongs to an unassigned outlet.")
    lines = (await db.execute(select(OrderLine).where(OrderLine.order_id == order.id).order_by(OrderLine.created_at.asc()))).scalars().all()
    checks = (await db.execute(select(Check).where(Check.order_id == order.id).order_by(Check.created_at.asc()))).scalars().all()
    tickets = (await db.execute(select(Ticket).where(Ticket.order_id == order.id).order_by(Ticket.sent_at.asc()))).scalars().all()
    d = _serialize_order(order, ctx)
    d["lines"] = [_serialize_line(l, ctx) for l in lines]
    sizes = select(Variant.id, MenuItem.label_en, Variant.size_code).join(MenuItem, MenuItem.id == Variant.item_id)
    names = {str(i): f"{label} ({size})" for i, label, size in (await db.execute(sizes.where(Variant.id.in_([l.variant_id for l in lines])))).all()}
    for row in d["lines"]:
        row["item_label"] = names.get(str(row["variant_id"]))
    d["checks"] = [serialize_model(c) for c in checks] if ctx.can_view_bills else []
    d["tickets"] = [serialize_model(t) for t in tickets]
    progress = await _build_order_readiness(db, order.id)
    ready, outstanding = progress["ready_count"], progress["outstanding_count"]
    state = "not_sent" if not progress["total_items"] else "ready" if progress["all_ready"] else "partially_ready" if ready else "preparing"
    d["fulfillment"] = {"ready": ready, "outstanding": outstanding, "state": state}
    return ok(d)


@router.post("/orders/{order_id}/submit")
async def submit_order(
    order_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-ORD-003: Fire unsent lines to assigned preparation stations."""
    cached = await check_idempotency(db, ctx.tenant_id, f"order_submit:{order_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    order = (await db.execute(select(Order).where(Order.id == order_id, Order.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not order:
        raise AppError(404, "NOT_FOUND", "Order not found.")
    if "order_version" in payload and payload["order_version"] is not None:
        if int(payload["order_version"]) != order.order_version:
            raise AppError(409, "STALE_VERSION", f"Order version mismatch: expected {payload['order_version']}, current {order.order_version}.")

    result = await submit_order_to_stations(
        db=db,
        order=order,
        actor_id=ctx.user.id,
        actor_name=ctx.user.login_name,
        send_key=payload.get("send_key") or idempotency_key,
    )
    res = ok({**serialize_model(order), "dispatch": result})
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"order_submit:{order_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/orders/{order_id}/cancel")
async def cancel_order(
    order_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:M")),
    db: AsyncSession = Depends(get_db),
):
    order = (
        await db.execute(select(Order).where(Order.id == order_id, Order.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not order:
        raise AppError(404, "NOT_FOUND", "Order not found.")
    if order.status == "cancelled":
        return ok(_serialize_order(order, ctx))
    if order.status in {"fulfilled", "closed"}:
        raise AppError(409, "INVALID_STATE", "Fulfilled or closed orders cannot be cancelled.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "A cancellation reason is mandatory (FR-131 / NFR-36).")

    checks = (await db.execute(select(Check).where(Check.order_id == order.id))).scalars().all()
    if any(Decimal(str(c.paid_total)) > Decimal("0") or c.status == "settled" for c in checks):
        raise AppError(409, "PAID_ORDER", "The guest already paid; refund the payment instead of cancelling (FR-069).")

    # Block simple cancel if any ticket item has already started preparation
    tkts = (await db.execute(select(Ticket).where(Ticket.order_id == order.id))).scalars().all()
    tids = [t.id for t in tkts]
    items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id.in_(tids)))).scalars().all() if tids else []
    if any(ti.state_code in {"preparing", "ready"} for ti in items):
        raise AppError(409, "PREPARATION_ALREADY_STARTED", "Order has items in preparation; dispose/void individual items with waste reason (FR-050).")
    for ti in items:
        if ti.state_code == "queued":
            ti.state_code = "cancelled"
            ti.row_version += 1
    for t in tkts:
        t.status = "cancelled"
        t.row_version += 1
    for c in checks:
        if c.status != "closed":
            c.status = "closed"
            c.balance_due = Decimal("0.00")
            c.row_version += 1
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.order_id == order.id))).scalar_one_or_none()
    if pq:
        pq.state = "cancelled"
        pq.row_version += 1
    order.status = "cancelled"
    order.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "ORDER_CANCELLED", str(order.id), {"reason": reason}, outlet_id=order.outlet_id)
    await db.commit()
    return ok(_serialize_order(order, ctx))


@router.get("/orders/{order_id}/history")
async def order_history(
    order_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.orders:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, order_id)


# ─── M05 Order Lines (API-ORD-007..012) ────────────────────────────────────

@router.get("/order-lines")
async def list_order_lines(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    order_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(OrderLine).where(OrderLine.tenant_id == ctx.tenant_id).order_by(OrderLine.created_at.asc())
    if order_id:
        stmt = stmt.where(OrderLine.order_id == order_id)
    return await paginate_query(db, stmt, page, page_size, serializer=lambda l: _serialize_line(l, ctx))


@router.post("/order-lines/add")
async def add_order_line(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-ORD-011 / FR-011..FR-019 / FR-037..FR-040 / FR-044:
    - Validates channel/schedule availability & modifier group min/max cardinalities.
    - Snapshots effective price, route station, frozen recipe_id, and separate structured LineOptions vs free-text note.
    """
    oid = uuid.UUID(str(payload["order_id"]))
    order = (await db.execute(select(Order).where(Order.id == oid, Order.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not order:
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found.")
    if order.status in {"closed", "cancelled"}:
        raise AppError(409, "INVALID_STATE", "Cannot add items to a closed or cancelled order.")
    await _require_unsettled_bill(db, order.id)

    vid = uuid.UUID(str(payload["variant_id"]))
    variant = (await db.execute(select(Variant).where(Variant.id == vid, Variant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not variant:
        raise AppError(404, "VARIANT_NOT_FOUND", "Menu variant not found.")
    menu_item = (await db.execute(select(MenuItem).where(MenuItem.id == variant.item_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == order.outlet_id))).scalar_one()

    at_time = datetime.now(timezone.utc)
    await validate_item_channel_availability(db, menu_item, variant, outlet, order.channel, at_time)

    qty = q_qty(payload.get("quantity", 1))
    if qty <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Order quantity must be positive (Section 17).")

    raw_opts = payload.get("option_ids") or [o["option_id"] for o in payload.get("options", []) if isinstance(o, dict) and o.get("option_id")]
    opt_uuids = [uuid.UUID(str(x)) for x in raw_opts]
    chosen_opts, _ = await validate_and_resolve_options(db, ctx.tenant_id, menu_item.id, opt_uuids)

    unit_price = await resolve_effective_variant_price(
        db, ctx.tenant_id, outlet.id, order.channel, outlet.base_currency, variant, at_time
    )
    recipe = await resolve_active_recipe(db, ctx.tenant_id, variant.id, at_time)
    station = (await db.execute(select(Station).where(Station.id == menu_item.station_id))).scalar_one()

    opt_snap_list = [
        {
            "option_id": str(o.id),
            "option_code": o.option_code,
            "label_en": o.label_en,
            "label_km": o.label_km,
            "price_delta": float(o.price_delta),
            "quantity": 1,
            "ingredient_delta": o.ingredient_delta or {},
        }
        for o in chosen_opts
    ]

    note_text = str(payload["note"]).strip() if payload.get("note") else None
    dietary_flagged = bool(
        payload.get("dietary_flagged")
        or (note_text and any(w in note_text.lower() for w in ("allergy", "allergic", "nut", "gluten", "peanut", "dairy-free")))
    )

    ol = OrderLine(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        order_id=order.id,
        variant_id=variant.id,
        quantity=qty,
        billable_qty=qty,
        unit_price=unit_price,
        recipe_id=recipe.id if recipe else None,
        note=note_text,
        dietary_flagged=dietary_flagged,
        revision=1,
        sent_revision=0,
        option_snapshot={"options": opt_snap_list},
        route_snapshot={"station_id": str(station.id), "station_code": station.code, "station_name": station.name},
        line_state="draft",
    )
    db.add(ol)
    await db.flush()

    for o in chosen_opts:
        db.add(
            LineOption(
                tenant_id=ctx.tenant_id,
                created_by=ctx.user.id,
                line_id=ol.id,
                option_id=o.id,
                quantity=Decimal("1"),
                price_delta=o.price_delta,
                preparation_text=o.label_en,
            )
        )

    order.order_version += 1
    order.row_version += 1

    # Recalculate open leaf check automatically
    open_chk = (
        await db.execute(
            select(Check).where(
                Check.order_id == order.id,
                Check.parent_id.is_(None),
                Check.status.in_(["open", "partially_paid"]),
            )
        )
    ).scalars().first()
    if open_chk:
        await recalculate_check(db, open_chk, eval_time=at_time)

    await db.commit()
    d = serialize_model(ol)
    d["check"] = serialize_model(open_chk) if open_chk else None
    return ok(d)


@router.get("/order-lines/{line_id}")
async def get_order_line(
    line_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == line_id, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "NOT_FOUND", "Order line not found.")
    lopts = (await db.execute(select(LineOption).where(LineOption.line_id == ol.id))).scalars().all()
    d = _serialize_line(ol, ctx)
    d["line_options"] = [serialize_model(lo) for lo in lopts]
    return ok(d)


@router.post("/order-lines/{line_id}/amend")
async def amend_order_line(
    line_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-ORD-009 / FR-038 / WF-04 / TS-067 / TS-068:
    - Preserves original revision in prior_snapshot when editing sent food.
    - If item preparation has already started, blocks silent edit and requires void/remake disposition!
    - If acknowledged/queued but unstarted, updates options/note and increments revision requiring station acknowledgment.
    """
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == line_id, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "NOT_FOUND", "Order line not found.")
    check_row_version(ol, payload)

    if ol.line_state == "voided":
        raise AppError(409, "INVALID_STATE", "A voided line cannot be amended.")
    if any(payload.get(k) is not None for k in ("option_ids", "quantity")):
        await _require_unsettled_bill(db, ol.order_id)
    old_quantity = Decimal(str(ol.quantity))
    tis = (await db.execute(select(TicketItem).where(TicketItem.line_id == ol.id))).scalars().all()
    if any(ti.state_code in {"preparing", "ready"} for ti in tis):
        raise AppError(
            409,
            "DISPOSITION_REQUIRED_AFTER_START",
            "Item preparation has already started; record disposal/remake rather than overwriting in-flight preparation (WF-04 / TS-068).",
        )

    variant = (await db.execute(select(Variant).where(Variant.id == ol.variant_id))).scalar_one()
    prior = {
        "revision": ol.revision,
        "note": ol.note,
        "option_snapshot": ol.option_snapshot,
        "quantity": str(ol.quantity),
    }
    history_snaps = list((ol.prior_snapshot or {}).get("revisions", []))
    history_snaps.append(prior)
    ol.prior_snapshot = {"revisions": history_snaps}

    if "option_ids" in payload and payload["option_ids"] is not None:
        opt_uuids = [uuid.UUID(str(x)) for x in payload["option_ids"]]
        chosen_opts, _ = await validate_and_resolve_options(db, ctx.tenant_id, variant.item_id, opt_uuids)
        # Replace LineOption rows
        old_los = (await db.execute(select(LineOption).where(LineOption.line_id == ol.id))).scalars().all()
        for olo in old_los:
            await db.delete(olo)
        opt_snap_list = []
        for o in chosen_opts:
            db.add(
                LineOption(
                    tenant_id=ctx.tenant_id,
                    created_by=ctx.user.id,
                    line_id=ol.id,
                    option_id=o.id,
                    quantity=Decimal("1"),
                    price_delta=o.price_delta,
                    preparation_text=o.label_en,
                )
            )
            opt_snap_list.append(
                {
                    "option_id": str(o.id),
                    "option_code": o.option_code,
                    "label_en": o.label_en,
                    "label_km": o.label_km,
                    "price_delta": float(o.price_delta),
                    "quantity": 1,
                    "ingredient_delta": o.ingredient_delta or {},
                }
            )
        ol.option_snapshot = {"options": opt_snap_list}

    if "note" in payload:
        ol.note = str(payload["note"]) if payload["note"] else None
    if "dietary_flagged" in payload:
        ol.dietary_flagged = bool(payload["dietary_flagged"])
    if "quantity" in payload and payload["quantity"] is not None:
        if q_qty(payload["quantity"]) <= Decimal("0"):
            raise AppError(422, "INVALID_QUANTITY", "Order quantity must be positive; void the line to remove it (Section 17).")
        if q_qty(payload["quantity"]) > ol.quantity:
            # Fewer is always possible; more of something that ran out is not
            item = (await db.execute(select(MenuItem).where(MenuItem.id == variant.item_id))).scalar_one()
            outlet = (await db.execute(select(Outlet).join(Order, Order.outlet_id == Outlet.id).where(Order.id == ol.order_id))).scalar_one()
            if await is_sold_out(db, outlet, item, variant):
                raise AppError(409, "VARIANT_SOLD_OUT", f"'{item.label_en}' ({variant.size_code}) is sold out at {outlet.code} (FR-012).")
        ol.quantity = q_qty(payload["quantity"])
        ol.billable_qty = ol.quantity
        seated = (await db.execute(select(SeatAllocation).where(SeatAllocation.line_id == ol.id))).scalars().all()
        if sum((Decimal(str(a.quantity)) for a in seated), Decimal("0")) > ol.quantity:
            raise AppError(409, "OVER_ALLOCATED_SEAT_QTY", "More of this item is assigned to seats than the new quantity; change the seats first (FR-033).")

    ol.revision += 1
    ol.row_version += 1

    # Update unstarted ticket_items in place and require station acknowledgment (FR-038, TS-067)
    for ti in tis:
        if ti.state_code == "queued":
            ti.line_revision = ol.revision
            combo_part = ti.attempt_key.partition(":combo")[2]
            ti.attempt_key = f"{ol.id}:r{ol.revision}" + (f":combo{combo_part}" if combo_part else "")
            ti.quantity = q_qty(Decimal(str(ti.quantity)) * Decimal(str(ol.quantity)) / old_quantity)
            ti.row_version += 1
            disp = dict(ti.item_display or {})
            if not combo_part or combo_part == "0" or disp.get("options"):
                disp["options"] = (ol.option_snapshot or {}).get("options", [])
            disp["note"] = ol.note
            disp["dietary_flagged"] = ol.dietary_flagged
            disp["amended"] = True
            ti.item_display = disp
            tkt = (await db.execute(select(Ticket).where(Ticket.id == ti.ticket_id))).scalar_one()
            tkt.acknowledged_at = None
            tkt.requires_note_ack = True
            tkt.status = "queued"
            ol.sent_revision = ol.revision

    open_chk = (
        await db.execute(
            select(Check).where(
                Check.order_id == ol.order_id,
                Check.parent_id.is_(None),
                Check.status.in_(["open", "partially_paid"]),
            )
        )
    ).scalars().first()
    if open_chk:
        await recalculate_check(db, open_chk)
        _require_not_overpaid(open_chk)

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "ORDER_LINE_AMENDED", str(ol.id), {"prior": prior, "new_revision": ol.revision})
    await db.commit()
    return ok(serialize_model(ol))


@router.post("/order-lines/{line_id}/void")
async def void_order_line(
    line_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == line_id, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "NOT_FOUND", "Order line not found.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Void reason is mandatory (FR-131 / NFR-36).")

    if ol.line_state == "voided":
        return ok(serialize_model(ol))
    chk = await _require_unsettled_bill(db, ol.order_id)

    ol.line_state = "voided"
    ol.billable_qty = Decimal("0")
    ol.row_version += 1

    tis = (await db.execute(select(TicketItem).where(TicketItem.line_id == ol.id))).scalars().all()
    for ti in tis:
        if ti.state_code == "queued":
            ti.state_code = "cancelled"
        elif ti.state_code in {"preparing", "ready"}:
            ti.state_code = "disposed"
            await _record_disposal_loss(db, ctx, ti, reason)
        ti.row_version += 1
    for seat in (await db.execute(select(SeatAllocation).where(SeatAllocation.line_id == ol.id))).scalars().all():
        await db.delete(seat)
    await db.flush()
    for ticket_id in {ti.ticket_id for ti in tis}:
        await _refresh_ticket_state(db, ticket_id)

    if chk:
        await recalculate_check(db, chk)
        _require_not_overpaid(chk)

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "ORDER_LINE_VOIDED", str(ol.id), {"reason": reason, "revision": ol.revision}, outlet_id=ctx.active_outlet_id)
    await db.commit()
    return ok(serialize_model(ol))


@router.get("/order-lines/{line_id}/history")
async def order_line_history(
    line_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.order_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, line_id)


# ─── M05 Line Options (API-ORD-013..018) ───────────────────────────────────

@router.get("/line-options")
async def list_line_options(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    line_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(LineOption).where(LineOption.tenant_id == ctx.tenant_id).order_by(LineOption.created_at.asc())
    if line_id:
        stmt = stmt.where(LineOption.line_id == line_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/line-options", status_code=201)
async def create_line_option(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:C")),
    db: AsyncSession = Depends(get_db),
):
    lid = uuid.UUID(str(payload["line_id"]))
    opt_id = uuid.UUID(str(payload["option_id"]))
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == lid, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "LINE_NOT_FOUND", "Order line not found.")
    _require_unsent_line(ol)
    await _require_unsettled_bill(db, ol.order_id)
    variant = (await db.execute(select(Variant).where(Variant.id == ol.variant_id))).scalar_one()
    # Validate option belongs to the same menu item (FR-040)
    opt = (await db.execute(select(Option).where(Option.id == opt_id, Option.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not opt or not opt.active:
        raise AppError(404, "OPTION_NOT_FOUND", "Option not found.")
    mg = (await db.execute(select(ModifierGroup).where(ModifierGroup.id == opt.group_id))).scalar_one()
    if mg.item_id != variant.item_id:
        raise AppError(422, "FOREIGN_ITEM_OPTION", "Option belongs to another menu item (FR-040 / AC-040).")

    lo = LineOption(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        line_id=ol.id,
        option_id=opt.id,
        quantity=q_qty(payload.get("quantity", 1)),
        price_delta=opt.price_delta,
        preparation_text=str(payload.get("preparation_text") or opt.label_en),
    )
    db.add(lo)
    await db.flush()
    group_count = (
        await db.execute(
            select(LineOption).join(Option, Option.id == LineOption.option_id).where(LineOption.line_id == ol.id, Option.group_id == mg.id)
        )
    ).scalars().all()
    if len(group_count) > mg.max_choices:
        raise AppError(422, "MODIFIER_CARDINALITY_VIOLATION", f"Modifier group '{mg.group_name}' allows at most {mg.max_choices} choice(s) (FR-013).")
    await _sync_line_options(db, ol)
    await db.commit()
    return ok(serialize_model(lo))


@router.get("/line-options/{lo_id}")
async def get_line_option(
    lo_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:V")),
    db: AsyncSession = Depends(get_db),
):
    lo = (await db.execute(select(LineOption).where(LineOption.id == lo_id, LineOption.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lo:
        raise AppError(404, "NOT_FOUND", "Line option not found.")
    return ok(serialize_model(lo))


@router.patch("/line-options/{lo_id}")
async def update_line_option(
    lo_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:U")),
    db: AsyncSession = Depends(get_db),
):
    lo = (await db.execute(select(LineOption).where(LineOption.id == lo_id, LineOption.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lo:
        raise AppError(404, "NOT_FOUND", "Line option not found.")
    check_row_version(lo, payload)
    if "quantity" in payload and payload["quantity"] is not None:
        ol = (await db.execute(select(OrderLine).where(OrderLine.id == lo.line_id))).scalar_one()
        _require_unsent_line(ol)
        await _require_unsettled_bill(db, ol.order_id)
        if q_qty(payload["quantity"]) <= Decimal("0"):
            raise AppError(422, "INVALID_QUANTITY", "Option quantity must be positive.")
        lo.quantity = q_qty(payload["quantity"])
    if "preparation_text" in payload and payload["preparation_text"] is not None:
        lo.preparation_text = str(payload["preparation_text"])
    lo.row_version += 1
    await _sync_line_options(db, (await db.execute(select(OrderLine).where(OrderLine.id == lo.line_id))).scalar_one())
    await db.commit()
    return ok(serialize_model(lo))


@router.post("/line-options/{lo_id}/apply")
async def apply_line_option(
    lo_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:M")),
    db: AsyncSession = Depends(get_db),
):
    lo = (await db.execute(select(LineOption).where(LineOption.id == lo_id, LineOption.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lo:
        raise AppError(404, "NOT_FOUND", "Line option not found.")
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == lo.line_id))).scalar_one()
    _require_unsent_line(ol)
    await _require_unsettled_bill(db, ol.order_id)
    await _sync_line_options(db, ol)
    await db.commit()
    return ok(serialize_model(lo))


@router.get("/line-options/{lo_id}/history")
async def line_option_history(
    lo_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.line_options:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, lo_id)


# ─── M05 Handoffs (API-ORD-019..024) ───────────────────────────────────────

async def _build_order_readiness(db: AsyncSession, order_id: uuid.UUID) -> dict[str, Any]:
    tkts = (await db.execute(select(Ticket).where(Ticket.order_id == order_id, Ticket.status != "cancelled"))).scalars().all()
    tids = [t.id for t in tkts]
    items = (
        (await db.execute(select(TicketItem).where(TicketItem.ticket_id.in_(tids), TicketItem.state_code.notin_(["cancelled", "disposed"])))).scalars().all()
        if tids
        else []
    )
    ready_items = [serialize_model(i) for i in items if i.state_code == "ready"]
    pending_items = [serialize_model(i) for i in items if i.state_code != "ready"]
    return {
        "total_items": len(items),
        "ready_count": len(ready_items),
        "outstanding_count": len(pending_items),
        "all_ready": len(items) > 0 and len(pending_items) == 0,
        "ready_items": ready_items,
        "outstanding_items": pending_items,
    }


@router.get("/handoffs")
async def list_handoffs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    order_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Handoff).where(Handoff.tenant_id == ctx.tenant_id).order_by(Handoff.confirmed_at.desc())
    if order_id:
        stmt = stmt.where(Handoff.order_id == order_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/handoffs", status_code=201)
async def create_handoff(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = uuid.UUID(str(payload["order_id"]))
    order = (await db.execute(select(Order).where(Order.id == oid))).scalar_one_or_none()
    if not order:
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found.")
    if order.status == "cancelled":
        raise AppError(409, "INVALID_STATE", "A cancelled order cannot be handed over.")
    readiness = await _build_order_readiness(db, oid)
    h = Handoff(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        order_id=oid,
        actor_id=ctx.user.id,
        handoff_type=str(payload.get("handoff_type") or "counter_pickup"),
        recipient_ref=payload.get("recipient_ref"),
        item_refs=readiness,
        completed=False,
    )
    db.add(h)
    await db.commit()
    return ok(serialize_model(h))


@router.get("/handoffs/{handoff_id}")
async def get_handoff(
    handoff_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:V")),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Handoff).where(Handoff.id == handoff_id, Handoff.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not h:
        raise AppError(404, "NOT_FOUND", "Handoff not found.")
    readiness = await _build_order_readiness(db, h.order_id)
    d = serialize_model(h)
    d["readiness"] = readiness
    return ok(d)


@router.patch("/handoffs/{handoff_id}")
async def update_handoff(
    handoff_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:U")),
    db: AsyncSession = Depends(get_db),
):
    h = (await db.execute(select(Handoff).where(Handoff.id == handoff_id, Handoff.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not h:
        raise AppError(404, "NOT_FOUND", "Handoff not found.")
    check_row_version(h, payload)
    if "recipient_ref" in payload:
        h.recipient_ref = payload["recipient_ref"]
    h.row_version += 1
    await db.commit()
    return ok(serialize_model(h))


@router.post("/handoffs/{handoff_id}/complete")
async def complete_handoff(
    handoff_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-ORD-023 / FR-041, FR-042, TS-020, TS-070:
    - Withhold full completion when outstanding station items remain unless allow_partial=True is explicitly authorized.
    - Repeating confirmation leaves one completed handoff.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"handoff_complete:{handoff_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    h = (await db.execute(select(Handoff).where(Handoff.id == handoff_id, Handoff.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not h:
        raise AppError(404, "NOT_FOUND", "Handoff not found.")
    if h.completed:
        return ok(serialize_model(h))
    order = (await db.execute(select(Order).where(Order.id == h.order_id).with_for_update())).scalar_one()
    if order.status in {"fulfilled", "closed"}:
        raise AppError(409, "ALREADY_HANDED_OVER", "This order was already handed over; the first confirmation stands (FR-042 / AC-042).")

    readiness = await _build_order_readiness(db, h.order_id)
    if not readiness["all_ready"] and not bool(payload.get("allow_partial")):
        raise AppError(
            409,
            "OUTSTANDING_STATION_ITEMS",
            f"Cannot complete final handoff: {readiness['outstanding_count']} station item(s) still pending preparation (FR-041 / TS-070).",
            details=readiness,
        )

    now = datetime.now(timezone.utc)
    h.completed = True
    h.actor_id = ctx.user.id
    h.confirmed_at = now
    h.item_refs = readiness
    h.row_version += 1

    if readiness["all_ready"]:
        order.status = "fulfilled"
        order.row_version += 1
        tkts = (await db.execute(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "ready"))).scalars().all()
        for t in tkts:
            t.status = "handed_over"
        pq = (await db.execute(select(PickupQueue).where(PickupQueue.order_id == order.id))).scalar_one_or_none()
        if pq:
            pq.state = "collected"
            pq.collected_at = now
        await close_order_if_complete(db, order)

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "HANDOFF_COMPLETED", str(h.id), serialize_model(h), outlet_id=order.outlet_id)
    res = ok(serialize_model(h))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"handoff_complete:{handoff_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/handoffs/{handoff_id}/history")
async def handoff_history(
    handoff_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("ord.handoffs:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, handoff_id)


# ─── M06 Stations (API-KDS-001..006) ───────────────────────────────────────

@router.get("/stations")
async def list_stations(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Station), Station, ctx, outlet_id).order_by(Station.code.asc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/stations", status_code=201)
async def create_station(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, payload)
    st = Station(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        code=str(payload.get("code") or "BAR").upper(),
        name=str(payload["name"]),
        name_km=str(payload.get("name_km") or payload["name"]),
        device_profile=str(payload.get("device_profile") or "KDS_TOUCH_15"),
        fallback_printer=payload.get("fallback_printer"),
        target_prep_seconds=int(payload.get("target_prep_seconds", 300)),
        display_online=bool(payload.get("display_online", True)),
        active=bool(payload.get("active", True)),
    )
    db.add(st)
    await db.commit()
    return ok(serialize_model(st))


@router.get("/stations/{station_id}")
async def get_station(
    station_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:V")),
    db: AsyncSession = Depends(get_db),
):
    st = (await db.execute(select(Station).where(Station.id == station_id, Station.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not st:
        raise AppError(404, "NOT_FOUND", "Station not found.")
    return ok(serialize_model(st))


@router.patch("/stations/{station_id}")
async def update_station(
    station_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:U")),
    db: AsyncSession = Depends(get_db),
):
    st = (await db.execute(select(Station).where(Station.id == station_id, Station.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not st:
        raise AppError(404, "NOT_FOUND", "Station not found.")
    check_row_version(st, payload)
    for f in ("code", "name", "name_km", "device_profile", "fallback_printer", "target_prep_seconds", "display_online", "active"):
        if f in payload and payload[f] is not None:
            setattr(st, f, payload[f])
    st.row_version += 1
    await db.commit()
    return ok(serialize_model(st))


@router.post("/stations/{station_id}/activate")
async def activate_station(
    station_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:M")),
    db: AsyncSession = Depends(get_db),
):
    st = (await db.execute(select(Station).where(Station.id == station_id, Station.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not st:
        raise AppError(404, "NOT_FOUND", "Station not found.")
    st.active = True
    if "display_online" in payload:
        st.display_online = bool(payload["display_online"])
    st.row_version += 1
    await db.commit()
    return ok(serialize_model(st))


@router.get("/stations/{station_id}/history")
async def station_history(
    station_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.stations:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, station_id)


# ─── M06 Tickets (API-KDS-007..014) ────────────────────────────────────────

def _serialize_kds_ticket(t: Ticket, items: list[TicketItem], order: Order | None, station: Station | None) -> dict[str, Any]:
    """
    FR-048, FR-053, NFR-34, FR-118:
    - Exposes queue_age_seconds separately from active_prep_seconds + late escalation flag.
    - Excludes guest addresses, phone numbers, loyalty balances, and payment credentials!
    """
    now = datetime.now(timezone.utc)
    sent = t.sent_at if t.sent_at.tzinfo else t.sent_at.replace(tzinfo=timezone.utc)
    ack = (t.acknowledged_at if t.acknowledged_at.tzinfo else t.acknowledged_at.replace(tzinfo=timezone.utc)) if t.acknowledged_at else None
    start = (t.started_at if t.started_at.tzinfo else t.started_at.replace(tzinfo=timezone.utc)) if t.started_at else None
    ready = (t.ready_at if t.ready_at.tzinfo else t.ready_at.replace(tzinfo=timezone.utc)) if t.ready_at else None

    queue_end = ack or start or ready or now
    queue_age_s = max(0, int((queue_end - sent).total_seconds()))
    active_prep_s = max(0, int(((ready or now) - start).total_seconds())) if start else 0
    total_elapsed_s = max(0, int(((ready or now) - sent).total_seconds()))
    target_s = station.target_prep_seconds if station else 300

    d = serialize_model(t)
    d["station_name"] = station.name if station else ""
    d["station_code"] = station.code if station else ""
    d["pickup_no"] = order.pickup_no if order else None
    d["channel"] = order.channel if order else None
    d["order_no"] = order.doc_no if order else None
    d["queue_age_seconds"] = queue_age_s
    d["active_prep_seconds"] = active_prep_s
    d["total_elapsed_seconds"] = total_elapsed_s
    d["target_seconds"] = target_s
    d["ack_overdue"] = (ack is None) and (queue_age_s >= 30)
    d["prep_late"] = (t.status not in {"ready", "handed_over", "cancelled"}) and (total_elapsed_s > target_s)
    d["items"] = [serialize_model(i) for i in items]
    return d


@router.get("/tickets")
async def list_tickets(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    station_id: uuid.UUID | None = None,
    status: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Ticket), Ticket, ctx, outlet_id).order_by(Ticket.sent_at.desc())
    if station_id:
        stmt = stmt.where(Ticket.station_id == station_id)
    if status:
        # One or several, for example status=queued,preparing
        stmt = stmt.where(Ticket.status.in_(status.split(",")))
    res = await paginate_query(db, stmt, page, page_size)
    tids = [uuid.UUID(i["id"]) for i in res["items"]]
    if tids:
        tkts = (await db.execute(select(Ticket).where(Ticket.id.in_(tids)))).scalars().all()
        t_map = {t.id: t for t in tkts}
        all_items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id.in_(tids)))).scalars().all()
        items_by_t: dict[uuid.UUID, list[TicketItem]] = {}
        for ti in all_items:
            items_by_t.setdefault(ti.ticket_id, []).append(ti)
        ords = {o.id: o for o in (await db.execute(select(Order).where(Order.id.in_({t.order_id for t in tkts})))).scalars().all()}
        sts = {s.id: s for s in (await db.execute(select(Station).where(Station.id.in_({t.station_id for t in tkts})))).scalars().all()}
        enriched = [
            _serialize_kds_ticket(t_map[uid], items_by_t.get(uid, []), ords.get(t_map[uid].order_id), sts.get(t_map[uid].station_id))
            for uid in tids
            if uid in t_map
        ]
        res["items"] = enriched
        res["data"] = enriched
    return res


@router.post("/tickets", status_code=201)
async def create_ticket(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:C")),
    db: AsyncSession = Depends(get_db),
):
    order = (await db.execute(select(Order).where(Order.id == uuid.UUID(str(payload["order_id"]))))).scalar_one_or_none()
    station = (await db.execute(select(Station).where(Station.id == uuid.UUID(str(payload["station_id"]))))).scalar_one_or_none()
    if not order or not station or order.outlet_id != station.outlet_id:
        raise AppError(422, "INVALID_REFERENCE", "Order and station must belong to the same outlet (SEC-15).")
    if order.status not in {"submitted", "fulfilled"}:
        raise AppError(409, "ORDER_NOT_RELEASED", "Tickets are released by sending the order to its stations (FR-043).")
    oid = order.outlet_id
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "TKT")
    t = Ticket(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        station_id=uuid.UUID(str(payload["station_id"])),
        order_id=uuid.UUID(str(payload["order_id"])),
        doc_no=doc_no,
        status="queued",
        send_key=str(payload.get("send_key") or uuid.uuid4().hex),
        sent_at=datetime.now(timezone.utc),
    )
    db.add(t)
    await db.commit()
    return ok(serialize_model(t))


@router.get("/tickets/{ticket_id}")
async def get_ticket(
    ticket_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:V")),
    db: AsyncSession = Depends(get_db),
):
    """TS-073 / FR-003 / SEC-02: Deny ticket contents if paired terminal or grant belongs to another outlet."""
    t = (await db.execute(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not t:
        raise AppError(404, "NOT_FOUND", "Ticket not found.")
    if t.outlet_id not in ctx.authorized_outlet_ids or (ctx.active_outlet_id and t.outlet_id != ctx.active_outlet_id):
        raise AppError(403, "OUTLET_FORBIDDEN", "Station device cannot access tickets from another outlet (TS-073).")
    items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id == t.id))).scalars().all()
    order = (await db.execute(select(Order).where(Order.id == t.order_id))).scalar_one_or_none()
    station = (await db.execute(select(Station).where(Station.id == t.station_id))).scalar_one_or_none()
    return ok(_serialize_kds_ticket(t, list(items), order, station))


@router.patch("/tickets/{ticket_id}")
async def update_ticket(
    ticket_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:U")),
    db: AsyncSession = Depends(get_db),
):
    t = (await db.execute(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not t:
        raise AppError(404, "NOT_FOUND", "Ticket not found.")
    check_row_version(t, payload)
    t.row_version += 1
    await db.commit()
    return ok(serialize_model(t))


@router.post("/tickets/{ticket_id}/acknowledge")
async def acknowledge_ticket(
    ticket_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:M")),
    db: AsyncSession = Depends(get_db),
):
    t = (await db.execute(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not t:
        raise AppError(404, "NOT_FOUND", "Ticket not found.")
    if t.acknowledged_at is None:
        t.acknowledged_at = datetime.now(timezone.utc)
        t.updated_by = ctx.user.id
    if t.status == "queued":
        t.status = "acknowledged"
    t.row_version += 1
    await db.commit()
    return await get_ticket(ticket_id, ctx, db)


@router.post("/tickets/start")
async def start_ticket(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-KDS-013: Start all queued items on a station ticket and issue frozen recipe ingredients."""
    cached = await check_idempotency(db, ctx.tenant_id, "ticket_start", idempotency_key, payload)
    if cached is not None:
        return cached

    tid = uuid.UUID(str(payload["ticket_id"]))
    t = (await db.execute(select(Ticket).where(Ticket.id == tid, Ticket.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not t:
        raise AppError(404, "NOT_FOUND", "Ticket not found.")
    items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id == t.id))).scalars().all()
    results = []
    for ti in items:
        if ti.state_code == "queued":
            r = await start_ticket_item_and_issue_recipe(db, ti, ctx.user.id, ctx.user.login_name)
            results.append(r)
    res = ok({"ticket": serialize_model(t), "item_starts": [_mask_issue_cost(r, ctx) for r in results]})
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "ticket_start", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/tickets/{ticket_id}/ready")
async def mark_ticket_ready(
    ticket_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:M")),
    db: AsyncSession = Depends(get_db),
):
    t = (await db.execute(select(Ticket).where(Ticket.id == ticket_id, Ticket.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not t:
        raise AppError(404, "NOT_FOUND", "Ticket not found.")
    if t.status in {"ready", "handed_over"}:
        return await get_ticket(ticket_id, ctx, db)
    if t.status == "cancelled":
        raise AppError(409, "INVALID_STATE", "A cancelled ticket cannot be marked ready.")
    now = datetime.now(timezone.utc)
    items = (await db.execute(select(TicketItem).where(TicketItem.ticket_id == t.id))).scalars().all()
    for ti in items:
        if ti.state_code == "queued":
            await start_ticket_item_and_issue_recipe(db, ti, ctx.user.id, ctx.user.login_name)
        if ti.state_code == "preparing":
            ti.state_code = "ready"
            ti.ready_at = now
            ti.row_version += 1
    await db.flush()
    await _refresh_ticket_state(db, t.id)
    await db.commit()
    return await get_ticket(ticket_id, ctx, db)


@router.get("/tickets/{ticket_id}/history")
async def ticket_history(
    ticket_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.tickets:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, ticket_id)


# ─── M06 Ticket Items (API-KDS-015..020) ───────────────────────────────────

@router.get("/ticket-items")
async def list_ticket_items(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ticket_id: uuid.UUID | None = None,
    state_code: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(TicketItem).where(TicketItem.tenant_id == ctx.tenant_id).order_by(TicketItem.created_at.asc())
    if ticket_id:
        stmt = stmt.where(TicketItem.ticket_id == ticket_id)
    if state_code:
        stmt = stmt.where(TicketItem.state_code == state_code)
    return await paginate_query(db, stmt, page, page_size)


@router.get("/ticket-items/{item_id}")
async def get_ticket_item(
    item_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:V")),
    db: AsyncSession = Depends(get_db),
):
    ti = (await db.execute(select(TicketItem).where(TicketItem.id == item_id, TicketItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ti:
        raise AppError(404, "NOT_FOUND", "Ticket item not found.")
    return ok(serialize_model(ti))


@router.post("/ticket-items/start")
async def start_ticket_item_endpoint(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-KDS-019 / FR-049: Atomic preparation start + single recipe issue."""
    cached = await check_idempotency(db, ctx.tenant_id, "ticket_item_start", idempotency_key, payload)
    if cached is not None:
        return cached
    ti_id = uuid.UUID(str(payload["ticket_item_id"]))
    ti = (await db.execute(select(TicketItem).where(TicketItem.id == ti_id, TicketItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ti:
        raise AppError(404, "NOT_FOUND", "Ticket item not found.")
    result = await start_ticket_item_and_issue_recipe(db, ti, ctx.user.id, ctx.user.login_name)
    res = ok({**serialize_model(ti), "issue_result": _mask_issue_cost(result, ctx)})
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "ticket_item_start", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/ticket-items/{item_id}/start")
async def start_ticket_item_by_path(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:M")),
    db: AsyncSession = Depends(get_db),
):
    merged = {**payload, "ticket_item_id": str(item_id)}
    return await start_ticket_item_endpoint(merged, idempotency_key, ctx, db)


@router.post("/ticket-items/{item_id}/finish")
async def finish_ticket_item(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:M")),
    db: AsyncSession = Depends(get_db),
):
    ti = (await db.execute(select(TicketItem).where(TicketItem.id == item_id, TicketItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ti:
        raise AppError(404, "NOT_FOUND", "Ticket item not found.")
    if ti.state_code == "ready":
        return ok(serialize_model(ti))
    if ti.state_code in {"cancelled", "disposed"}:
        raise AppError(409, "INVALID_STATE", "A cancelled or disposed item cannot be finished.")
    if ti.state_code == "queued":
        await start_ticket_item_and_issue_recipe(db, ti, ctx.user.id, ctx.user.login_name)
    ti.state_code = "ready"
    ti.ready_at = datetime.now(timezone.utc)
    ti.row_version += 1
    await db.flush()
    await _refresh_ticket_state(db, ti.ticket_id)
    await db.commit()
    return ok(serialize_model(ti))


@router.post("/ticket-items/{item_id}/cancel")
async def cancel_or_dispose_ticket_item(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-KDS-018 / FR-050 / AC-050 / BR-KDS-03:
    - Distinguish cancellation before preparation (zero issue) from disposal after start (one recorded loss, already_issued=True).
    """
    ti = (await db.execute(select(TicketItem).where(TicketItem.id == item_id, TicketItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ti:
        raise AppError(404, "NOT_FOUND", "Ticket item not found.")
    reason = str(payload.get("reason") or "Cancelled at station")
    tkt = (await db.execute(select(Ticket).where(Ticket.id == ti.ticket_id))).scalar_one()

    if ti.state_code in {"cancelled", "disposed"}:
        # Repeating the action must not record the loss a second time (AC-050).
        d = serialize_model(ti)
        d["disposition"] = "cancelled_before_start" if ti.state_code == "cancelled" else "disposed_after_start"
        return ok(d)
    if tkt.status == "handed_over":
        raise AppError(409, "INVALID_STATE", "The item was already handed over; use a refund or a remake.")

    if ti.state_code == "queued":
        ti.state_code = "cancelled"
        disposition = "cancelled_before_start"
    else:
        ti.state_code = "disposed"
        disposition = "disposed_after_start"
        await _record_disposal_loss(db, ctx, ti, reason)
    ti.row_version += 1
    await db.flush()
    await _refresh_ticket_state(db, tkt.id)
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TICKET_ITEM_CANCELLED", str(ti.id), {"disposition": disposition, "reason": reason}, outlet_id=tkt.outlet_id)
    await db.commit()
    d = serialize_model(ti)
    d["disposition"] = disposition
    return ok(d)


@router.get("/ticket-items/{item_id}/history")
async def ticket_item_history(
    item_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.ticket_items:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, item_id)


# ─── M06 Remakes (API-KDS-021..026) ────────────────────────────────────────

@router.get("/remakes")
async def list_remakes(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Remake).where(Remake.tenant_id == ctx.tenant_id).order_by(Remake.created_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/remakes", status_code=201)
async def create_remake(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:C")),
    db: AsyncSession = Depends(get_db),
):
    ti_id = uuid.UUID(str(payload["ticket_item_id"]))
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Remake reason is mandatory (FR-051).")
    source = (await db.execute(select(TicketItem).where(TicketItem.id == ti_id))).scalar_one_or_none()
    if not source:
        raise AppError(404, "TICKET_ITEM_NOT_FOUND", "Preparation item not found.")
    if source.state_code not in {"preparing", "ready"}:
        raise AppError(409, "INVALID_STATE", "Only an item that is being prepared or ready can be remade; edit a waiting item instead.")
    pending = (await db.execute(select(Remake).where(Remake.ticket_item_id == ti_id))).scalars().first()
    if pending:
        raise AppError(409, "REMAKE_EXISTS", "A remake was already requested for this item.", details={"remake_id": str(pending.id)})
    rm = Remake(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        ticket_item_id=ti_id,
        reason=reason,
        requested_by=ctx.user.id,
        status="requested",
    )
    db.add(rm)
    await db.commit()
    return ok(serialize_model(rm))


@router.get("/remakes/{remake_id}")
async def get_remake(
    remake_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:V")),
    db: AsyncSession = Depends(get_db),
):
    rm = (await db.execute(select(Remake).where(Remake.id == remake_id, Remake.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rm:
        raise AppError(404, "NOT_FOUND", "Remake not found.")
    return ok(serialize_model(rm))


@router.patch("/remakes/{remake_id}")
async def update_remake(
    remake_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:U")),
    db: AsyncSession = Depends(get_db),
):
    rm = (await db.execute(select(Remake).where(Remake.id == remake_id, Remake.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rm:
        raise AppError(404, "NOT_FOUND", "Remake not found.")
    check_row_version(rm, payload)
    if "reason" in payload and payload["reason"]:
        rm.reason = str(payload["reason"])
    rm.row_version += 1
    await db.commit()
    return ok(serialize_model(rm))


@router.post("/remakes/{remake_id}/authorize")
async def authorize_remake(
    remake_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-KDS-025 / FR-051, FR-052, WF-08, TS-024, TS-068, TS-079:
    - Marks original item disposed (recording already_issued waste if started).
    - Creates linked replacement TicketItem with its own attempt_key and ZERO new customer charge!
    - Optionally starts replacement immediately if start_immediately=True.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"remake_auth:{remake_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    rm = (await db.execute(select(Remake).where(Remake.id == remake_id, Remake.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rm:
        raise AppError(404, "NOT_FOUND", "Remake not found.")
    if rm.replacement_id is not None:
        return ok(serialize_model(rm))

    orig_ti = (await db.execute(select(TicketItem).where(TicketItem.id == rm.ticket_item_id))).scalar_one()
    tkt = (await db.execute(select(Ticket).where(Ticket.id == orig_ti.ticket_id))).scalar_one()

    if orig_ti.state_code not in {"preparing", "ready"}:
        raise AppError(409, "INVALID_STATE", "The original item was already cancelled or disposed.")
    orig_ti.state_code = "disposed"
    orig_ti.row_version += 1
    await _record_disposal_loss(db, ctx, orig_ti, rm.reason)

    new_display = dict(orig_ti.item_display or {})
    if payload.get("replacement_option_ids") is not None:
        # Options come from the menu, never as free data from the station (FR-040).
        line = (await db.execute(select(OrderLine).where(OrderLine.id == orig_ti.line_id))).scalar_one()
        variant = (await db.execute(select(Variant).where(Variant.id == line.variant_id))).scalar_one()
        chosen, _ = await validate_and_resolve_options(
            db, ctx.tenant_id, variant.item_id, [uuid.UUID(str(x)) for x in payload["replacement_option_ids"]]
        )
        new_display["options"] = [_option_snapshot(o) for o in chosen]
    new_display["remake_of"] = str(orig_ti.id)

    rep_ti = TicketItem(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        ticket_id=orig_ti.ticket_id,
        line_id=orig_ti.line_id,
        line_revision=orig_ti.line_revision,
        quantity=orig_ti.quantity,
        state_code="queued",
        attempt_key=f"remake:{rm.id}",
        is_remake=True,
        item_display=new_display,
    )
    db.add(rep_ti)
    await db.flush()

    tkt.status = "preparing"
    tkt.ready_at = None
    tkt.row_version += 1
    order = (await db.execute(select(Order).where(Order.id == tkt.order_id))).scalar_one()
    if order.status in {"fulfilled", "closed"}:
        order.status = "submitted"
        order.row_version += 1
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.order_id == order.id))).scalar_one_or_none()
    if pq and pq.state != "preparing":
        pq.state, pq.ready_at, pq.collected_at = "preparing", None, None

    rm.approved_by = ctx.user.id
    rm.replacement_id = rep_ti.id
    rm.status = "authorized"
    rm.row_version += 1

    if payload.get("start_immediately"):
        await start_ticket_item_and_issue_recipe(db, rep_ti, ctx.user.id, ctx.user.login_name)

    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "REMAKE_AUTHORIZED",
        str(rm.id),
        {"original_ticket_item": str(orig_ti.id), "replacement_ticket_item": str(rep_ti.id), "reason": rm.reason},
        outlet_id=tkt.outlet_id,
    )
    d = serialize_model(rm)
    d["replacement_item"] = serialize_model(rep_ti)
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"remake_auth:{remake_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/remakes/{remake_id}/history")
async def remake_history(
    remake_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("kds.remakes:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, remake_id)
