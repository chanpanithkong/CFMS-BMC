from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Header, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import apply_outlet_scope, check_row_version, entity_history_response, paginate_query
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import CurrentUserContext, require_permission
from app.core.exceptions import AppError
from app.models.bil_pay_fin import (
    CashEntry,
    Check,
    CheckLine,
    Closing,
    FxRate,
    Journal,
    PaymentEvent,
    Receipt,
    Refund,
    Shift,
    Split,
    Tender,
)
from app.models.flr_ord_kds import Order, OrderLine, SeatAllocation
from app.models.iam_mnu_prc import Outlet, Terminal
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Customer, DeviceJob, LoyaltyRule, PointEvent
from app.schemas.common import ok, serialize_model
from app.services.common import (
    check_idempotency,
    compute_trading_date,
    next_document_number,
    post_balanced_journal,
    q_money,
    q_qty,
    record_audit_event,
    save_idempotency,
)
from app.services.pdf_service import render_receipt_80mm_pdf
from app.services.provider_signature import signature_is_valid
from app.services.pos_engine import distribute_exact_minor_units, finalize_settled_check, recalculate_check

router = APIRouter(tags=["M07 Billing, M08 Payments & M15 Finance"])


MERCHANT_CODE = "ICTBMC"


# ─── Shared rules ──────────────────────────────────────────────────────────

async def _is_fully_complimentary(db: AsyncSession, chk: Check) -> bool:
    if Decimal(str(chk.total)) != Decimal("0"):
        return False
    return (await db.execute(select(CheckLine.id).where(CheckLine.check_id == chk.id).limit(1))).first() is not None


def _pricing_parts(chk: Check) -> tuple[Decimal, Decimal]:
    snap = chk.pricing_snapshot or {}
    return Decimal(str(snap.get("exclusive_tax", "0"))), Decimal(str(snap.get("inclusive_tax", "0")))


async def _open_shift(db: AsyncSession, ctx: CurrentUserContext, outlet_id: uuid.UUID, currency: str | None) -> Shift | None:
    """The caller's till if known, otherwise the caller's own shift, otherwise any open shift of the outlet."""
    stmt = select(Shift).where(Shift.outlet_id == outlet_id, Shift.status == "open").order_by(Shift.opened_at.desc())
    if currency:
        stmt = stmt.where(Shift.currency == currency)
    if ctx.terminal_id:
        stmt = stmt.where(Shift.terminal_id == ctx.terminal_id)
    shifts = (await db.execute(stmt)).scalars().all()
    return next((s for s in shifts if s.cashier_id == ctx.user.id), shifts[0] if shifts else None)


# ─── M07 Checks (API-BIL-001..007) ─────────────────────────────────────────

@router.get("/checks")
async def list_checks(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    order_id: uuid.UUID | None = None,
    status: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Check), Check, ctx, outlet_id).order_by(Check.created_at.desc())
    if order_id:
        stmt = stmt.where(Check.order_id == order_id)
    if status:
        stmt = stmt.where(Check.status == status)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/checks", status_code=201)
async def create_check(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:C")),
    db: AsyncSession = Depends(get_db),
):
    ord_id = uuid.UUID(str(payload["order_id"]))
    order = (await db.execute(select(Order).where(Order.id == ord_id, Order.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not order:
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found.")
    if order.status == "cancelled":
        raise AppError(409, "INVALID_STATE", "A cancelled order cannot be billed.")
    existing = (
        await db.execute(select(Check).where(Check.order_id == order.id, Check.parent_id.is_(None)))
    ).scalars().first()
    if existing:
        raise AppError(
            409,
            "CHECK_EXISTS",
            "The order already has a bill; split that bill instead of creating a second one (FR-057).",
            details={"check_id": str(existing.id)},
        )
    outlet = (await db.execute(select(Outlet).where(Outlet.id == order.outlet_id))).scalar_one()
    chk_no = await next_document_number(db, ctx.tenant_id, outlet.code, "CHK", period_key=str(order.business_date.year))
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
    await recalculate_check(db, chk)
    await db.commit()
    return ok(serialize_model(chk))


@router.get("/checks/{check_id}")
async def get_check(
    check_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:V")),
    db: AsyncSession = Depends(get_db),
):
    chk = (await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "NOT_FOUND", "Check not found.")
    if chk.outlet_id not in ctx.authorized_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Check belongs to an unassigned outlet.")
    clines = (await db.execute(select(CheckLine).where(CheckLine.check_id == chk.id))).scalars().all()
    tenders = (await db.execute(select(Tender).where(Tender.check_id == chk.id))).scalars().all()
    children = (await db.execute(select(Check).where(Check.parent_id == chk.id))).scalars().all()
    rcp = (await db.execute(select(Receipt).where(Receipt.check_id == chk.id, Receipt.is_final.is_(True)))).scalar_one_or_none()
    d = serialize_model(chk)
    d["check_lines"] = [serialize_model(cl) for cl in clines]
    d["tenders"] = [serialize_model(t) for t in tenders]
    d["children"] = [serialize_model(c) for c in children]
    d["receipt"] = serialize_model(rcp) if rcp else None
    return ok(d)


@router.patch("/checks/{check_id}")
async def update_check(
    check_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:U")),
    db: AsyncSession = Depends(get_db),
):
    chk = (await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "NOT_FOUND", "Check not found.")
    if chk.status in {"settled", "closed"}:
        raise AppError(409, "CLOSED_CHECK_IMMUTABLE", "Cannot modify a settled or closed check (TS-086).")
    check_row_version(chk, payload)
    chk.row_version += 1
    await db.commit()
    return ok(serialize_model(chk))


@router.post("/checks/{check_id}/calculate")
async def calculate_check_endpoint(
    check_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-BIL-005 / FR-055: Server-side check recalculation."""
    chk = (await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "NOT_FOUND", "Check not found.")
    check_row_version(chk, payload)
    await recalculate_check(db, chk, apply_offers=bool(payload.get("apply_offers", True)))
    await db.commit()
    return await get_check(check_id, ctx, db)


@router.post("/checks/{check_id}/close")
async def close_check_endpoint(
    check_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-BIL-006 / FR-056, FR-064: Block closure while any unapplied balance or open child remains."""
    cached = await check_idempotency(db, ctx.tenant_id, f"check_close:{check_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    chk = (await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "NOT_FOUND", "Check not found.")

    if chk.status == "split":
        children = (await db.execute(select(Check).where(Check.parent_id == chk.id))).scalars().all()
        if not children or any(c.status not in {"settled", "closed"} for c in children):
            raise AppError(409, "OPEN_CHILD_CHECKS", "Split parent check can close only after all child checks are settled (FR-064 / AC-064).")
        chk.status = "closed"
        chk.balance_due = Decimal("0.00")
    elif chk.status == "open" and await _is_fully_complimentary(db, chk):
        # Nothing to collect: a fully complimentary bill settles without a tender (FR-063).
        chk.status = "settled"
        await finalize_settled_check(db, chk, ctx.user.id, ctx.user.login_name)
    else:
        if Decimal(str(chk.balance_due)) > Decimal("0") or chk.status not in {"settled", "closed"}:
            raise AppError(
                409,
                "UNSETTLED_BALANCE",
                f"Cannot close check while balance_due {chk.balance_due} remains unapplied (FR-056 / AC-056).",
            )

    chk.row_version += 1
    res = ok(serialize_model(chk))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"check_close:{check_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/checks/{check_id}/history")
async def check_history(
    check_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.checks:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, check_id)


# ─── M07 Check Lines (API-BIL-008..013) ────────────────────────────────────

@router.get("/check-lines")
async def list_check_lines(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    check_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CheckLine).where(CheckLine.tenant_id == ctx.tenant_id).order_by(CheckLine.created_at.asc())
    if check_id:
        stmt = stmt.where(CheckLine.check_id == check_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/check-lines", status_code=201)
async def create_check_line(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-057 / AC-057 / TS-026: Allocate each ordered quantity at most once across active leaf checks."""
    chk = (await db.execute(select(Check).where(Check.id == uuid.UUID(str(payload["check_id"]))).with_for_update())).scalar_one_or_none()
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == uuid.UUID(str(payload["line_id"]))))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    if not ol or ol.line_state == "voided":
        raise AppError(404, "LINE_NOT_FOUND", "Order line not found.")
    if ol.order_id != chk.order_id:
        raise AppError(422, "ORDER_MISMATCH", "The item belongs to another order (FR-057).")
    req_qty = q_qty(payload.get("quantity", 1))
    if req_qty <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Allocated quantity must be positive.")

    allocated = (
        await db.execute(
            select(func.coalesce(func.sum(CheckLine.quantity), 0))
            .join(Check, Check.id == CheckLine.check_id)
            .where(CheckLine.line_id == ol.id, Check.status.notin_(["split", "closed"]))
        )
    ).scalar_one()
    if Decimal(str(allocated)) + req_qty > Decimal(str(ol.billable_qty)):
        raise AppError(
            409,
            "OVER_ALLOCATED_QUANTITY",
            f"Ordered line quantity ({ol.billable_qty}) is already allocated across active checks (FR-057 / TS-026).",
        )
    if chk.parent_id is not None or chk.status != "open":
        raise AppError(409, "PAID_CHECK_PROTECTED", "Items can be added only to an open, unsplit bill.")
    # The bill always carries every active item of its order, so recalculating adds the missing one at the server's price (SEC-16).
    await recalculate_check(db, chk)
    cl = (await db.execute(select(CheckLine).where(CheckLine.check_id == chk.id, CheckLine.line_id == ol.id))).scalars().first()
    await db.commit()
    return ok(serialize_model(cl))


@router.get("/check-lines/{cl_id}")
async def get_check_line(
    cl_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    cl = (await db.execute(select(CheckLine).where(CheckLine.id == cl_id, CheckLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "NOT_FOUND", "Check line not found.")
    return ok(serialize_model(cl))


@router.patch("/check-lines/{cl_id}")
async def update_check_line(
    cl_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:U")),
    db: AsyncSession = Depends(get_db),
):
    cl = (await db.execute(select(CheckLine).where(CheckLine.id == cl_id, CheckLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "NOT_FOUND", "Check line not found.")
    check_row_version(cl, payload)
    cl.row_version += 1
    await db.commit()
    return ok(serialize_model(cl))


@router.post("/check-lines/{cl_id}/allocate")
async def allocate_check_line(
    cl_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-057 / FR-060: move an item, or part of it, between two unpaid shares of the same split bill."""
    cl = (await db.execute(select(CheckLine).where(CheckLine.id == cl_id, CheckLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "NOT_FOUND", "Check line not found.")
    target_check_id = uuid.UUID(str(payload["target_check_id"]))
    move_qty = q_qty(payload.get("quantity", cl.quantity))
    if move_qty <= Decimal("0") or move_qty > Decimal(str(cl.quantity)):
        raise AppError(409, "OVER_ALLOCATED_QUANTITY", "Requested allocation exceeds remaining check line quantity (FR-057).")

    locked = {
        c.id: c
        for c in (
            await db.execute(select(Check).where(Check.id.in_([cl.check_id, target_check_id])).order_by(Check.id).with_for_update())
        ).scalars()
    }
    source_chk, target_chk = locked.get(cl.check_id), locked.get(target_check_id)
    if not target_chk or not source_chk:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    for c in (source_chk, target_chk):
        if c.status != "open" or Decimal(str(c.paid_total)) > Decimal("0"):
            raise AppError(409, "PAID_CHECK_PROTECTED", "Items cannot move from or to a bill that is paid, partly paid or split (FR-060).")
    if source_chk.id == target_chk.id or source_chk.parent_id is None or source_chk.parent_id != target_chk.parent_id:
        raise AppError(422, "ORDER_MISMATCH", "Items move only between two shares of the same split bill.")

    ratio = move_qty / Decimal(str(cl.quantity))
    whole = move_qty == Decimal(str(cl.quantity))
    moved_gross = Decimal(str(cl.gross)) if whole else q_money(Decimal(str(cl.gross)) * ratio)
    moved_disc = Decimal(str(cl.allocated_discount)) if whole else q_money(Decimal(str(cl.allocated_discount)) * ratio)
    if whole:
        cl.check_id = target_chk.id
        moved = cl
    else:
        cl.quantity = q_qty(Decimal(str(cl.quantity)) - move_qty)
        cl.gross = q_money(Decimal(str(cl.gross)) - moved_gross)
        cl.allocated_discount = q_money(Decimal(str(cl.allocated_discount)) - moved_disc)
        cl.net = q_money(cl.gross - cl.allocated_discount)
        moved = CheckLine(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            check_id=target_chk.id,
            line_id=cl.line_id,
            quantity=move_qty,
            gross=moved_gross,
            allocated_discount=moved_disc,
            net=q_money(moved_gross - moved_disc),
        )
        db.add(moved)
    cl.row_version += 1
    await db.flush()
    await _rebalance_pair(db, source_chk, target_chk)
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "CHECK_LINE_ALLOCATED", str(cl.id),
        {"from": source_chk.doc_no, "to": target_chk.doc_no, "quantity": str(move_qty)}, outlet_id=source_chk.outlet_id,
    )
    await db.commit()
    return ok({"remaining": None if whole else serialize_model(cl), "allocated": serialize_model(moved), "checks": [serialize_model(source_chk), serialize_model(target_chk)]})


async def _rebalance_pair(db: AsyncSession, a: Check, b: Check) -> None:
    """Recompute two shares from their items; service and taxes of both are divided again, so their sum stays the same."""
    nets, grosses, discounts = [], [], []
    for c in (a, b):
        rows = (await db.execute(select(CheckLine).where(CheckLine.check_id == c.id))).scalars().all()
        grosses.append(sum((Decimal(str(r.gross)) for r in rows), Decimal("0")))
        discounts.append(sum((Decimal(str(r.allocated_discount)) for r in rows), Decimal("0")))
        nets.append(grosses[-1] - discounts[-1])
    parts = [_pricing_parts(c) for c in (a, b)]
    service = distribute_exact_minor_units(Decimal(str(a.service)) + Decimal(str(b.service)), nets)
    exclusive = distribute_exact_minor_units(parts[0][0] + parts[1][0], nets)
    inclusive = distribute_exact_minor_units(parts[0][1] + parts[1][1], nets)
    for i, c in enumerate((a, b)):
        c.subtotal, c.discount, c.service = grosses[i], discounts[i], service[i]
        c.tax = exclusive[i] + inclusive[i]
        c.total = nets[i] + service[i] + exclusive[i]
        c.balance_due = c.total
        c.pricing_snapshot = {**(c.pricing_snapshot or {}), "exclusive_tax": str(exclusive[i]), "inclusive_tax": str(inclusive[i])}
        c.row_version += 1


@router.get("/check-lines/{cl_id}/history")
async def check_line_history(
    cl_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.check_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, cl_id)


# ─── M07 Splits (API-BIL-014..020 + high-level /checks/{id}/split) ─────────

@router.post("/checks/{check_id}/split")
async def split_open_check(
    check_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-033, FR-034, FR-058, FR-059, FR-060, FR-064, TS-027, TS-074: split an open check
    - 'equal' into parts ($10 / 3 -> 3.33, 3.33, 3.34), 'by_amount' into given amounts,
    - 'by_seat' along the seat allocations, 'by_item' into groups of items; items in no group form a last share.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"check_split:{check_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    parent = (
        await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not parent:
        raise AppError(404, "NOT_FOUND", "Check not found.")
    if parent.status != "open" or Decimal(str(parent.paid_total)) > Decimal("0"):
        raise AppError(409, "PAID_PORTION_PROTECTED", "Cannot split a check that already has settled/paid portions (FR-060).")
    if parent.parent_id is not None:
        raise AppError(409, "ALREADY_A_SHARE", "A share of a split bill cannot be split again; reverse the split first.")
    waiting = (await db.execute(select(Tender.id).where(Tender.check_id == parent.id, Tender.status.in_(["pending", "uncertain", "verified"])))).first()
    if waiting:
        raise AppError(409, "PAYMENT_PENDING", "A payment for this bill is still waiting for confirmation.")

    if not (parent.pricing_snapshot or {}).get("calculated_at"):
        await recalculate_check(db, parent)
    parent_total = q_money(parent.total)
    if parent_total <= Decimal("0"):
        raise AppError(409, "NOTHING_TO_SPLIT", "The bill has nothing to pay.")

    order = (await db.execute(select(Order).where(Order.id == parent.order_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == parent.outlet_id))).scalar_one()
    method = str(payload.get("split_method") or "equal")
    parent_lines = (
        await db.execute(select(CheckLine).where(CheckLine.check_id == parent.id).order_by(CheckLine.created_at.asc()))
    ).scalars().all()

    # Each share: seat number, weight for amounts, and quantity per item for the item based methods
    seat_nos: list[int] = []
    weights: list[Decimal] = []
    quantities: list[dict[uuid.UUID, Decimal]] = []

    if method == "equal":
        parts = int(payload.get("parts", 2))
        if parts < 2 or parts > 20:
            raise AppError(422, "INVALID_PARTS", "Equal split parts must be between 2 and 20.")
        if parent_total < Decimal("0.01") * parts:
            raise AppError(422, "INVALID_PARTS", "The bill is too small for that many shares.")
        weights = [Decimal("1")] * parts
        seat_nos = list(range(1, parts + 1))
    elif method == "by_amount":
        weights = [q_money(a) for a in (payload.get("amounts") or [])]
        if len(weights) < 2 or any(w <= Decimal("0") for w in weights) or sum(weights, Decimal("0.00")) != parent_total:
            raise AppError(422, "SPLIT_SUM_MISMATCH", f"Child amounts must be positive and sum exactly to {parent_total} (Section 17).")
        seat_nos = list(range(1, len(weights) + 1))
    elif method == "by_seat":
        if not order.session_id:
            raise AppError(422, "SESSION_REQUIRED", "Seat-based split requires a table session.")
        line_ids = [cl.line_id for cl in parent_lines]
        allocs = (await db.execute(select(SeatAllocation).where(SeatAllocation.line_id.in_(line_ids)))).scalars().all()
        for cl in parent_lines:
            seated = sum((Decimal(str(a.quantity)) for a in allocs if a.line_id == cl.line_id), Decimal("0"))
            if seated != Decimal(str(cl.quantity)):
                raise AppError(
                    409,
                    "UNALLOCATED_SHARED_ITEMS",
                    "Cannot finish seat splitting while unassigned shared items remain (FR-034 / AC-034).",
                    details={"unallocated_line_id": str(cl.line_id), "remaining_qty": float(Decimal(str(cl.quantity)) - seated)},
                )
        seat_nos = sorted({a.seat_no for a in allocs})
        for seat in seat_nos:
            share: dict[uuid.UUID, Decimal] = {}
            for a in allocs:
                if a.seat_no == seat:
                    share[a.line_id] = share.get(a.line_id, Decimal("0")) + Decimal(str(a.quantity))
            quantities.append(share)
    elif method == "by_item":
        left = {cl.line_id: Decimal(str(cl.quantity)) for cl in parent_lines}
        for group in payload.get("groups") or []:
            share = {}
            for entry in group:
                lid = uuid.UUID(str(entry["line_id"]))
                qty = q_qty(entry.get("quantity", 1))
                if lid not in left:
                    raise AppError(422, "LINE_NOT_ON_CHECK", "A selected item is not on this bill.")
                if qty <= Decimal("0") or qty > left[lid]:
                    raise AppError(409, "OVER_ALLOCATED_QUANTITY", "An item is selected more often than it was ordered (FR-057).")
                left[lid] -= qty
                share[lid] = share.get(lid, Decimal("0")) + qty
            if share:
                quantities.append(share)
        rest = {lid: qty for lid, qty in left.items() if qty > Decimal("0")}
        if rest:
            quantities.append(rest)
        seat_nos = list(range(1, len(quantities) + 1))
    else:
        raise AppError(422, "UNSUPPORTED_SPLIT_METHOD", f"Split method '{method}' not supported.")

    if method in {"by_seat", "by_item"} and len(quantities) < 2:
        raise AppError(422, "INVALID_PARTS", "A split needs at least two shares.")

    excl_tax, incl_tax = _pricing_parts(parent)
    count = len(seat_nos)
    share_lines: list[list[CheckLine]] = [[] for _ in range(count)]
    if quantities:
        gross = [Decimal("0.00")] * count
        discount = [Decimal("0.00")] * count
        for cl in parent_lines:
            per_share = [q.get(cl.line_id, Decimal("0")) for q in quantities]
            g_shares = distribute_exact_minor_units(q_money(cl.gross), per_share)
            d_shares = distribute_exact_minor_units(q_money(cl.allocated_discount), per_share)
            for i, qty in enumerate(per_share):
                if qty > Decimal("0"):
                    gross[i] += g_shares[i]
                    discount[i] += d_shares[i]
                    share_lines[i].append(
                        CheckLine(
                            tenant_id=ctx.tenant_id,
                            created_by=ctx.user.id,
                            line_id=cl.line_id,
                            quantity=qty,
                            gross=g_shares[i],
                            allocated_discount=d_shares[i],
                            net=q_money(g_shares[i] - d_shares[i]),
                        )
                    )
        weights = [g - d for g, d in zip(gross, discount)]
        service = distribute_exact_minor_units(q_money(parent.service), weights)
        exclusive = distribute_exact_minor_units(q_money(excl_tax), weights)
        inclusive = distribute_exact_minor_units(q_money(incl_tax), weights)
        totals = [weights[i] + service[i] + exclusive[i] for i in range(count)]
    else:
        totals = distribute_exact_minor_units(parent_total, weights)
        discount = distribute_exact_minor_units(q_money(parent.discount), weights)
        service = distribute_exact_minor_units(q_money(parent.service), weights)
        exclusive = distribute_exact_minor_units(q_money(excl_tax), weights)
        inclusive = distribute_exact_minor_units(q_money(incl_tax), weights)
        # Derived last, so every share adds up on its own as well as with the others
        gross = [totals[i] - service[i] - exclusive[i] + discount[i] for i in range(count)]

    earlier = (await db.execute(select(func.count()).select_from(Check).where(Check.parent_id == parent.id))).scalar_one()
    created_children: list[Check] = []
    created_splits: list[Split] = []
    for i in range(count):
        child = Check(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            outlet_id=outlet.id,
            doc_no=f"{parent.doc_no}-S{earlier + i + 1}",
            status="open",
            order_id=order.id,
            currency=parent.currency,
            subtotal=gross[i],
            discount=discount[i],
            service=service[i],
            tax=exclusive[i] + inclusive[i],
            total=totals[i],
            paid_total=Decimal("0.00"),
            balance_due=totals[i],
            parent_id=parent.id,
            seat_no=seat_nos[i],
            pricing_snapshot={
                "split_from": parent.doc_no,
                "split_method": method,
                "share_index": i + 1,
                "exclusive_tax": str(exclusive[i]),
                "inclusive_tax": str(inclusive[i]),
            },
        )
        db.add(child)
        await db.flush()
        for cl in share_lines[i]:
            cl.check_id = child.id
            db.add(cl)
        sp = Split(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            source_id=parent.id,
            target_id=child.id,
            split_method=method,
            amount=totals[i],
            committed=True,
        )
        db.add(sp)
        created_children.append(child)
        created_splits.append(sp)

    parent.status = "split"
    parent.balance_due = Decimal("0.00")
    parent.row_version += 1
    await db.flush()
    for child in created_children:
        if Decimal(str(child.total)) == Decimal("0"):
            # A guest whose items were all complimentary has nothing to pay.
            child.status = "settled"
            await finalize_settled_check(db, child, ctx.user.id, ctx.user.login_name)

    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "CHECK_SPLIT_COMMITTED",
        str(parent.id),
        {"method": method, "children": [{"doc_no": c.doc_no, "total": str(c.total)} for c in created_children]},
        outlet_id=outlet.id,
    )
    res = ok(
        {
            "parent": serialize_model(parent),
            "children": [serialize_model(c) for c in created_children],
            "splits": [serialize_model(s) for s in created_splits],
        }
    )
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"check_split:{check_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/splits")
async def list_splits(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    source_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Split).where(Split.tenant_id == ctx.tenant_id).order_by(Split.created_at.desc())
    if source_id:
        stmt = stmt.where(Split.source_id == source_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/splits", status_code=201)
async def create_split_record(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:C")),
    db: AsyncSession = Depends(get_db),
):
    """API-BIL-015: same operation as /checks/{id}/split; shares are always created together so their sum is exact."""
    return await split_open_check(uuid.UUID(str(payload["source_id"])), payload, idempotency_key, ctx, db)


@router.get("/splits/{split_id}")
async def get_split(
    split_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:V")),
    db: AsyncSession = Depends(get_db),
):
    sp = (await db.execute(select(Split).where(Split.id == split_id, Split.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sp:
        raise AppError(404, "NOT_FOUND", "Split not found.")
    return ok(serialize_model(sp))


@router.patch("/splits/{split_id}")
async def update_split(
    split_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:U")),
    db: AsyncSession = Depends(get_db),
):
    sp = (await db.execute(select(Split).where(Split.id == split_id, Split.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sp:
        raise AppError(404, "NOT_FOUND", "Split not found.")
    if sp.committed:
        raise AppError(409, "INVALID_STATE", "Committed split cannot be edited.")
    check_row_version(sp, payload)
    if "amount" in payload and payload["amount"] is not None:
        sp.amount = q_money(payload["amount"])
    sp.row_version += 1
    await db.commit()
    return ok(serialize_model(sp))


@router.post("/splits/{split_id}/commit")
async def commit_split(
    split_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"split_commit:{split_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    sp = (await db.execute(select(Split).where(Split.id == split_id, Split.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sp:
        raise AppError(404, "NOT_FOUND", "Split not found.")
    if sp.reversed:
        raise AppError(409, "INVALID_STATE", "A reversed split cannot be committed.")
    if not sp.committed:
        sp.committed = True
        sp.row_version += 1
    res = ok(serialize_model(sp))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"split_commit:{split_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/splits/{split_id}/reverse")
async def reverse_split(
    split_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-BIL-019 / FR-060 / AC-060: Protect paid portions from reassignment or merge."""
    cached = await check_idempotency(db, ctx.tenant_id, f"split_reverse:{split_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    sp = (await db.execute(select(Split).where(Split.id == split_id, Split.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sp:
        raise AppError(404, "NOT_FOUND", "Split not found.")
    parent = (await db.execute(select(Check).where(Check.id == sp.source_id).with_for_update())).scalar_one()
    if sp.reversed or parent.status != "split":
        raise AppError(409, "INVALID_STATE", "This split was already reversed or completed.")
    active_ids = (
        await db.execute(select(Split.target_id).where(Split.source_id == sp.source_id, Split.reversed.is_(False)))
    ).scalars().all()
    siblings = (await db.execute(select(Check).where(Check.id.in_(active_ids)).with_for_update())).scalars().all()
    waiting = (await db.execute(select(Tender.id).where(Tender.check_id.in_(active_ids), Tender.status.in_(["pending", "uncertain", "verified"])))).first()
    if waiting:
        raise AppError(409, "PAYMENT_PENDING", "A payment for one of the shares is still waiting for confirmation.")
    if any(c.status in {"settled", "partially_paid"} or Decimal(str(c.paid_total)) > Decimal("0") for c in siblings):
        raise AppError(409, "PAID_PORTION_PROTECTED", "A settled or partially paid child check cannot be merged or reversed (FR-060 / AC-060).")

    for c in siblings:
        c.status = "closed"
        c.balance_due = Decimal("0.00")
        c.row_version += 1
    parent.status = "open"
    parent.balance_due = parent.total
    parent.row_version += 1

    all_sps = (
        await db.execute(select(Split).where(Split.source_id == parent.id, Split.reversed.is_(False)))
    ).scalars().all()
    for s in all_sps:
        s.reversed = True
        s.reverse_reason = str(payload.get("reason") or "Split reversed")

    res = ok(serialize_model(sp))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"split_reverse:{split_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/splits/{split_id}/history")
async def split_history(
    split_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, split_id)


# ─── M07 Receipts (API-BIL-021..027) ───────────────────────────────────────

@router.get("/receipts")
async def list_receipts(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    check_id: uuid.UUID | None = None,
    q: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Receipt), Receipt, ctx, outlet_id).order_by(Receipt.issued_at.desc())
    if check_id:
        stmt = stmt.where(Receipt.check_id == check_id)
    if q:
        stmt = stmt.where(Receipt.receipt_no.ilike(f"%{q}%"))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/receipts", status_code=201)
async def create_receipt_preview_or_draft(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-061 / AC-061 / TS-028: A receipt preview cannot consume a final receipt number."""
    cid = uuid.UUID(str(payload["check_id"]))
    chk = (await db.execute(select(Check).where(Check.id == cid, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    is_preview = bool(payload.get("preview", True)) or chk.status != "settled"
    if is_preview:
        return ok(
            {
                "is_final": False,
                "receipt_no": f"PREVIEW-{chk.doc_no}",
                "check_id": str(chk.id),
                "subtotal": float(chk.subtotal),
                "discount": float(chk.discount),
                "service": float(chk.service),
                "tax": float(chk.tax),
                "total": float(chk.total),
                "balance_due": float(chk.balance_due),
            }
        )
    rcp = await finalize_settled_check(db, chk, ctx.user.id, ctx.user.login_name, locale=str(payload.get("locale") or "en"))
    await db.commit()
    return ok(serialize_model(rcp))


@router.get("/receipts/{receipt_id}")
async def get_receipt(
    receipt_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    rcp = (await db.execute(select(Receipt).where(Receipt.id == receipt_id, Receipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rcp:
        raise AppError(404, "NOT_FOUND", "Receipt not found.")
    return ok(serialize_model(rcp))


@router.get("/receipts/{receipt_id}/pdf")
async def download_receipt_80mm_pdf(
    receipt_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    rcp = (await db.execute(select(Receipt).where(Receipt.id == receipt_id, Receipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rcp:
        raise AppError(404, "NOT_FOUND", "Receipt not found.")
    pdf_bytes = render_receipt_80mm_pdf(rcp.receipt_no, rcp.snapshot or {}, is_reprint=rcp.reprint_count > 0)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{rcp.receipt_no}.pdf"'},
    )


@router.patch("/receipts/{receipt_id}")
async def update_receipt(
    receipt_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:U")),
    db: AsyncSession = Depends(get_db),
):
    rcp = (await db.execute(select(Receipt).where(Receipt.id == receipt_id, Receipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rcp:
        raise AppError(404, "NOT_FOUND", "Receipt not found.")
    check_row_version(rcp, payload)
    if "locale" in payload and payload["locale"]:
        rcp.locale = str(payload["locale"])
    rcp.row_version += 1
    await db.commit()
    return ok(serialize_model(rcp))


@router.post("/receipts/{receipt_id}/issue")
async def issue_receipt(
    receipt_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"receipt_issue:{receipt_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    rcp = (await db.execute(select(Receipt).where(Receipt.id == receipt_id, Receipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if rcp:
        return ok(serialize_model(rcp))
    # Also allow passing check_id in receipt_id for convenience
    chk = (await db.execute(select(Check).where(Check.id == receipt_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "NOT_FOUND", "Receipt or settled check not found.")
    if chk.status != "settled":
        raise AppError(409, "CHECK_UNSETTLED", "Final receipt can only be issued for a settled check (FR-061).")
    issued = await finalize_settled_check(db, chk, ctx.user.id, ctx.user.login_name)
    res = ok(serialize_model(issued))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"receipt_issue:{receipt_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/receipts/{receipt_id}/reprint")
async def reprint_receipt(
    receipt_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-BIL-026 / FR-062 / AC-062: Reprint historical receipt retaining same number and zero cash movements."""
    rcp = (await db.execute(select(Receipt).where(Receipt.id == receipt_id, Receipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rcp:
        raise AppError(404, "NOT_FOUND", "Receipt not found.")
    rcp.reprint_count += 1
    rcp.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "RECEIPT_REPRINTED", str(rcp.id), {"receipt_no": rcp.receipt_no, "reprint_count": rcp.reprint_count}, outlet_id=rcp.outlet_id)
    # The copy goes to the printer as its own durable job; no tender or cash entry is touched (FR-135, FR-136).
    db.add(
        DeviceJob(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            outlet_id=rcp.outlet_id,
            terminal_id=ctx.terminal_id,
            source_ref=str(rcp.id),
            job_type="receipt_reprint",
            operation_key=f"rcp-reprint:{rcp.receipt_no}:{rcp.reprint_count}",
            outcome="queued",
            attempt_count=1,
            payload={"receipt_no": rcp.receipt_no, "copy": rcp.reprint_count},
        )
    )
    await db.commit()
    d = serialize_model(rcp)
    d["duplicate_marker"] = True
    return ok(d)


@router.get("/receipts/{receipt_id}/history")
async def receipt_history(
    receipt_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("bil.receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, receipt_id)


# ─── M08 FX Rates (API-PAY-020..025) ───────────────────────────────────────

@router.get("/fx-rates")
async def list_fx_rates(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(FxRate).where(FxRate.tenant_id == ctx.tenant_id).order_by(FxRate.effective_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/fx-rates", status_code=201)
async def create_fx_rate(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:C")),
    db: AsyncSession = Depends(get_db),
):
    rate = Decimal(str(payload.get("rate", "0")))
    if rate <= Decimal("0"):
        raise AppError(422, "INVALID_FX_RATE", "Exchange rate must be positive (Section 17).")
    fx = FxRate(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        from_currency=str(payload["from_currency"]).upper(),
        to_currency=str(payload["to_currency"]).upper(),
        rate=rate,
        effective_at=datetime.now(timezone.utc),
        # Only finance or a supervisor puts a rate into use; anyone else leaves a draft for them (FR-071).
        published=bool(payload.get("published", True)) and ctx.can("PAY", "approve"),
    )
    db.add(fx)
    await db.commit()
    return ok(serialize_model(fx))


@router.get("/fx-rates/{fx_id}")
async def get_fx_rate(
    fx_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:V")),
    db: AsyncSession = Depends(get_db),
):
    fx = (await db.execute(select(FxRate).where(FxRate.id == fx_id, FxRate.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not fx:
        raise AppError(404, "NOT_FOUND", "FX rate not found.")
    return ok(serialize_model(fx))


@router.patch("/fx-rates/{fx_id}")
async def update_fx_rate(
    fx_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:U")),
    db: AsyncSession = Depends(get_db),
):
    fx = (await db.execute(select(FxRate).where(FxRate.id == fx_id, FxRate.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not fx:
        raise AppError(404, "NOT_FOUND", "FX rate not found.")
    check_row_version(fx, payload)
    if "rate" in payload and payload["rate"] is not None:
        if fx.published:
            raise AppError(409, "PUBLISHED_RATE_IMMUTABLE", "A rate in use keeps its value; add a new rate instead (FR-072).")
        if Decimal(str(payload["rate"])) <= Decimal("0"):
            raise AppError(422, "INVALID_FX_RATE", "Exchange rate must be positive (Section 17).")
        fx.rate = Decimal(str(payload["rate"]))
    fx.row_version += 1
    await db.commit()
    return ok(serialize_model(fx))


@router.post("/fx-rates/{fx_id}/publish")
async def publish_fx_rate(
    fx_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:A")),
    db: AsyncSession = Depends(get_db),
):
    fx = (await db.execute(select(FxRate).where(FxRate.id == fx_id, FxRate.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not fx:
        raise AppError(404, "NOT_FOUND", "FX rate not found.")
    fx.published = True
    fx.effective_at = datetime.now(timezone.utc)
    fx.row_version += 1
    await db.commit()
    return ok(serialize_model(fx))


@router.get("/fx-rates/{fx_id}/history")
async def fx_rate_history(
    fx_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, fx_id)


# ─── M08 Tenders (API-PAY-001..007) ────────────────────────────────────────

async def _resolve_fx_conversion(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    tender_currency: str,
    check_currency: str,
) -> tuple[FxRate | None, Decimal]:
    if tender_currency == check_currency:
        return None, Decimal("1")
    # Try direct tender_currency -> check_currency or inverse check_currency -> tender_currency (e.g. USD->KHR = 4000)
    inverse = (
        await db.execute(
            select(FxRate)
            .where(
                FxRate.tenant_id == tenant_id,
                FxRate.from_currency == check_currency,
                FxRate.to_currency == tender_currency,
                FxRate.published.is_(True),
            )
            .order_by(FxRate.effective_at.desc(), FxRate.row_version.desc())
        )
    ).scalars().first()
    if inverse and Decimal(str(inverse.rate)) > Decimal("0"):
        return inverse, Decimal(str(inverse.rate))

    direct = (
        await db.execute(
            select(FxRate)
            .where(
                FxRate.tenant_id == tenant_id,
                FxRate.from_currency == tender_currency,
                FxRate.to_currency == check_currency,
                FxRate.published.is_(True),
            )
            .order_by(FxRate.effective_at.desc(), FxRate.row_version.desc())
        )
    ).scalars().first()
    if direct and Decimal(str(direct.rate)) > Decimal("0"):
        return direct, (Decimal("1") / Decimal(str(direct.rate)))
    raise AppError(422, "FX_RATE_MISSING", f"No published FX rate between {check_currency} and {tender_currency}.")


@router.get("/tenders")
async def list_tenders(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    check_id: uuid.UUID | None = None,
    shift_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Tender), Tender, ctx, outlet_id).order_by(Tender.created_at.desc())
    if check_id:
        stmt = stmt.where(Tender.check_id == check_id)
    if shift_id:
        stmt = stmt.where(Tender.shift_id == shift_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/tenders", status_code=201)
async def create_tender(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:C")),
    db: AsyncSession = Depends(get_db),
):
    cid = uuid.UUID(str(payload["check_id"]))
    if payload.get("operation_key"):
        prior = (
            await db.execute(select(Tender).where(Tender.tenant_id == ctx.tenant_id, Tender.operation_key == str(payload["operation_key"])))
        ).scalar_one_or_none()
        if prior is not None:
            asked = payload.get("received", payload.get("amount"))
            if prior.check_id != cid or (asked is not None and q_money(asked, "0.0001") != q_money(prior.received, "0.0001")):
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "This operation key was used for a different payment (SEC-13).")
            return ok(serialize_model(prior))
    chk = (
        await db.execute(select(Check).where(Check.id == cid, Check.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not chk:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    if chk.status in {"settled", "closed", "split"}:
        raise AppError(409, "INVALID_STATE", "Check is already settled, split, or closed.")

    outlet = (await db.execute(select(Outlet).where(Outlet.id == chk.outlet_id))).scalar_one()
    method = str(payload.get("method") or "cash").lower()
    if method not in {"cash", "qr", "card"}:
        raise AppError(422, "INVALID_METHOD", "Payment method must be cash, qr or card.")
    t_cur = str(payload.get("currency") or chk.currency).upper()

    # Resolve shift (SEC-03: cash requires open drawer shift in matching currency or outlet default shift)
    shift_id: uuid.UUID
    if payload.get("shift_id"):
        shift_id = uuid.UUID(str(payload["shift_id"]))
        sh = (await db.execute(select(Shift).where(Shift.id == shift_id, Shift.tenant_id == ctx.tenant_id))).scalar_one_or_none()
        if not sh or sh.status != "open" or sh.outlet_id != outlet.id:
            raise AppError(409, "SHIFT_NOT_OPEN", "Referenced register shift is not open at this outlet (SEC-03).")
        if method == "cash" and sh.currency != t_cur:
            raise AppError(409, "SHIFT_CURRENCY_MISMATCH", f"Cash tender in {t_cur} requires an open {t_cur} drawer shift (LOC-03 / SEC-03).")
    else:
        sh = await _open_shift(db, ctx, outlet.id, t_cur if method == "cash" else None)
        if not sh:
            raise AppError(409, "OPEN_SHIFT_REQUIRED", f"An open {t_cur if method == 'cash' else ''} shift is required before collecting payment (SEC-03).")
        shift_id = sh.id

    fx_obj, units_per_check_cur = await _resolve_fx_conversion(db, ctx.tenant_id, t_cur, chk.currency)
    received = q_money(payload.get("received", payload.get("amount", chk.balance_due)), "0.0001")
    if received <= Decimal("0"):
        raise AppError(422, "INVALID_TENDER_AMOUNT", "Tender amount must be positive.")

    # Convert received into check currency
    received_in_chk = q_money(received / units_per_check_cur, "0.01")
    rem_due = q_money(chk.balance_due, "0.01")

    if method != "cash" and received_in_chk > rem_due:
        raise AppError(422, "OVER_TENDER_NOT_ALLOWED", "Non-cash tenders cannot exceed remaining check balance (Section 17).")

    applied_in_chk = min(received_in_chk, rem_due)
    tender_cur_applied = q_money(applied_in_chk * units_per_check_cur, "0.01")
    change_in_tender_cur = max(Decimal("0.00"), q_money(received - tender_cur_applied, "0.01")) if method == "cash" else Decimal("0.00")

    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "TND")
    op_key = str(payload.get("operation_key") or uuid.uuid4().hex)

    tnd = Tender(
        tenant_id=ctx.tenant_id,
        outlet_id=outlet.id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="pending",
        check_id=chk.id,
        shift_id=shift_id,
        method=method,
        currency=t_cur,
        received=received,
        applied=applied_in_chk,
        tender_currency_applied=tender_cur_applied,
        change_amount=change_in_tender_cur,
        operation_key=op_key,
        fx_id=fx_obj.id if fx_obj else None,
        fx_rate_snapshot=units_per_check_cur,
        provider_ref=payload.get("provider_ref"),
    )
    db.add(tnd)
    await db.flush()

    if bool(payload.get("auto_post")):
        if method != "cash":
            raise AppError(409, "PROVIDER_VERIFICATION_REQUIRED", "A QR or card payment is posted only after the provider confirms it (FR-067).")
        await _apply_tender_internal(db, tnd, ctx.user.id, ctx.user.login_name)

    await db.commit()
    return ok(serialize_model(tnd))


async def _apply_tender_internal(db: AsyncSession, tnd: Tender, actor_id: uuid.UUID, actor_name: str) -> Receipt | None:
    if tnd.status == "applied":
        return (await db.execute(select(Receipt).where(Receipt.check_id == tnd.check_id, Receipt.is_final.is_(True)))).scalar_one_or_none()

    chk = (await db.execute(select(Check).where(Check.id == tnd.check_id).with_for_update())).scalar_one()
    if chk.status in {"settled", "closed", "split"}:
        raise AppError(409, "CHECK_ALREADY_CLOSED", "Cannot apply tender to an already settled or split check.")

    rem = q_money(chk.balance_due, "0.01")
    if tnd.method == "cash":
        # The balance may have changed since the tender was typed in: apply what is due and give the rest back as change.
        shift = (await db.execute(select(Shift).where(Shift.id == tnd.shift_id))).scalar_one()
        if shift.status != "open":
            raise AppError(409, "SHIFT_NOT_OPEN", "The drawer shift of this payment is no longer open (SEC-03).")
        rate = Decimal(str(tnd.fx_rate_snapshot))
        tnd.applied = min(q_money(Decimal(str(tnd.received)) / rate, "0.01"), rem)
        tnd.tender_currency_applied = q_money(Decimal(str(tnd.applied)) * rate, "0.01")
        tnd.change_amount = max(Decimal("0.00"), q_money(Decimal(str(tnd.received)) - tnd.tender_currency_applied, "0.01"))
    elif tnd.status != "verified":
        raise AppError(409, "PROVIDER_VERIFICATION_REQUIRED", "The payment provider has not confirmed this payment (FR-065 / FR-067).")
    elif Decimal(str(tnd.applied)) > rem:
        raise AppError(409, "BALANCE_ALREADY_COVERED", "The bill now needs less than this payment; reconcile it as unapplied funds.")

    tnd.status = "applied"
    tnd.row_version += 1

    # FR-123, FR-124: Physical cash drawer entry ONLY for cash tenders; QR/electronic excluded from physical drawer!
    if tnd.method == "cash":
        existing_ce = (
            await db.execute(select(CashEntry).where(CashEntry.tender_id == tnd.id, CashEntry.reason_code == "sale"))
        ).scalar_one_or_none()
        if existing_ce is None:
            cash_drawer_amt = tnd.tender_currency_applied if Decimal(str(tnd.tender_currency_applied)) > 0 else tnd.applied
            db.add(
                CashEntry(
                    tenant_id=tnd.tenant_id,
                    outlet_id=tnd.outlet_id,
                    created_by=actor_id,
                    shift_id=tnd.shift_id,
                    tender_id=tnd.id,
                    signed_amount=cash_drawer_amt,
                    reason_code="sale",
                    event_ref=f"TND:{tnd.doc_no}:{tnd.id.hex[:8]}",
                )
            )

    chk.paid_total = q_money(Decimal(str(chk.paid_total)) + Decimal(str(tnd.applied)), "0.01")
    chk.balance_due = max(Decimal("0.00"), q_money(Decimal(str(chk.total)) - chk.paid_total, "0.01"))
    chk.row_version += 1

    receipt: Receipt | None = None
    if chk.balance_due == Decimal("0.00"):
        chk.status = "settled"
        receipt = await finalize_settled_check(db, chk, actor_id, actor_name)
    else:
        chk.status = "partially_paid"

    await db.flush()
    return receipt


@router.get("/tenders/{tender_id}")
async def get_tender(
    tender_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:V")),
    db: AsyncSession = Depends(get_db),
):
    tnd = (await db.execute(select(Tender).where(Tender.id == tender_id, Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tnd:
        raise AppError(404, "NOT_FOUND", "Tender not found.")
    return ok(serialize_model(tnd))


@router.patch("/tenders/{tender_id}")
async def update_tender(
    tender_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:U")),
    db: AsyncSession = Depends(get_db),
):
    tnd = (await db.execute(select(Tender).where(Tender.id == tender_id, Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tnd:
        raise AppError(404, "NOT_FOUND", "Tender not found.")
    if tnd.status != "pending":
        raise AppError(409, "INVALID_STATE", "Only pending tenders can be edited.")
    check_row_version(tnd, payload)
    if "provider_ref" in payload:
        tnd.provider_ref = payload["provider_ref"]
    tnd.row_version += 1
    await db.commit()
    return ok(serialize_model(tnd))


@router.post("/tenders/{tender_id}/authorize")
async def authorize_tender(
    tender_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:A")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PAY-005 / SEC-19: verify a payment by its provider reference when the automatic confirmation did not arrive.

    A supervisor or finance user, not the cashier who took the payment, confirms the reference seen in the merchant account.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"tender_auth:{tender_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    tnd = (await db.execute(select(Tender).where(Tender.id == tender_id, Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tnd:
        raise AppError(404, "NOT_FOUND", "Tender not found.")
    if tnd.status in {"verified", "applied"}:
        return ok(serialize_model(tnd))
    if tnd.status not in {"pending", "uncertain"}:
        raise AppError(409, "INVALID_STATE", f"A payment in state '{tnd.status}' cannot be verified.")
    if tnd.method != "cash":
        if tnd.created_by == ctx.user.id:
            raise AppError(409, "SEPARATION_OF_DUTIES", "Someone other than the person who took the payment must verify it (SEC-05).")
        reference = str(payload.get("provider_ref") or tnd.provider_ref or "").strip()
        if not reference:
            raise AppError(422, "PROVIDER_REFERENCE_REQUIRED", "Enter the provider's transaction reference (SEC-19).")
        used = (
            await db.execute(
                select(Tender.id).where(Tender.provider_ref == reference, Tender.id != tnd.id, Tender.status.in_(["verified", "applied"]))
            )
        ).first()
        if used:
            raise AppError(409, "REFERENCE_ALREADY_USED", "This provider reference already paid another bill (FR-068).")
        tnd.provider_ref = reference
        db.add(
            PaymentEvent(
                tenant_id=ctx.tenant_id,
                outlet_id=tnd.outlet_id,
                created_by=ctx.user.id,
                tender_id=tnd.id,
                provider_ref=reference,
                event_key=f"manual:{tnd.id}",
                amount=tnd.tender_currency_applied,
                currency=tnd.currency,
                outcome="verified_manually",
                resolution_code="REFERENCE_CHECKED",
            )
        )
        await record_audit_event(
            db, ctx.tenant_id, ctx.user.login_name, "TENDER_VERIFIED_MANUALLY", str(tnd.id),
            {"tender": tnd.doc_no, "provider_ref": reference, "amount": str(tnd.tender_currency_applied), "currency": tnd.currency},
            outlet_id=tnd.outlet_id,
        )
    tnd.status = "verified"
    tnd.row_version += 1
    res = ok(serialize_model(tnd))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"tender_auth:{tender_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/tenders/{tender_id}/post")
async def post_tender(
    tender_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-PAY-006 / FR-065, FR-066: Commit verified tender and settle check if balance reaches zero."""
    cached = await check_idempotency(db, ctx.tenant_id, f"tender_post:{tender_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    tnd = (await db.execute(select(Tender).where(Tender.id == tender_id, Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tnd:
        raise AppError(404, "NOT_FOUND", "Tender not found.")
    rcp = await _apply_tender_internal(db, tnd, ctx.user.id, ctx.user.login_name)
    chk = (await db.execute(select(Check).where(Check.id == tnd.check_id))).scalar_one()
    d = serialize_model(tnd)
    d["check"] = serialize_model(chk)
    d["receipt"] = serialize_model(rcp) if rcp else None
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"tender_post:{tender_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/tenders/{tender_id}/history")
async def tender_history(
    tender_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, tender_id)


# ─── M08 Payment Events (API-PAY-008..011) ─────────────────────────────────

@router.get("/payment-events")
async def list_payment_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PaymentEvent).where(PaymentEvent.tenant_id == ctx.tenant_id).order_by(PaymentEvent.received_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.get("/payment-events/{event_id}")
async def get_payment_event(
    event_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:V")),
    db: AsyncSession = Depends(get_db),
):
    ev = (await db.execute(select(PaymentEvent).where(PaymentEvent.id == event_id, PaymentEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ev:
        raise AppError(404, "NOT_FOUND", "Payment event not found.")
    return ok(serialize_model(ev))


@router.post("/payment-events/ingest")
async def ingest_payment_event(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_provider_signature: str | None = Header(default=None, alias="X-Provider-Signature"),
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PAY-011 / FR-067, FR-068, NFR-13, TS-030, TS-071, WF-07:
    - Accept only events signed by the provider, for this merchant, with the expected amount and currency.
    - Deduplicate repeated callbacks by event_key (100 identical callbacks -> 1 applied tender).
    - Queue unmatched, mismatched and late events as exceptions for finance.
    """
    event = {**payload, "event_key": payload.get("event_key") or idempotency_key}
    if not signature_is_valid(event, x_provider_signature):
        raise AppError(401, "INVALID_PROVIDER_SIGNATURE", "The payment confirmation is not signed by the provider (FR-067 / SEC-17).")
    return await _process_provider_event(event, ctx, db)


@router.post("/payment-events/simulate")
async def simulate_payment_event(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """Demo and training only: stands in for the provider's confirmation of a pending QR payment (PAYMENT_TEST_MODE)."""
    if not settings.PAYMENT_TEST_MODE:
        raise AppError(403, "TEST_MODE_OFF", "Simulated confirmations are switched off; wait for the provider or ask a supervisor to verify the reference.")
    tnd = (await db.execute(select(Tender).where(Tender.id == uuid.UUID(str(payload["tender_id"]))))).scalar_one_or_none()
    if not tnd or tnd.method == "cash":
        raise AppError(404, "NOT_FOUND", "QR or card payment not found.")
    if not tnd.provider_ref:
        tnd.provider_ref = f"TEST-{tnd.doc_no}"
    event = {
        "tender_id": str(tnd.id),
        "provider_ref": tnd.provider_ref,
        "event_key": f"test:{tnd.id}",
        "amount": str(tnd.tender_currency_applied),
        "currency": tnd.currency,
        "merchant_code": MERCHANT_CODE,
    }
    return await _process_provider_event(event, ctx, db)


async def _process_provider_event(event: dict[str, Any], ctx: CurrentUserContext, db: AsyncSession) -> dict[str, Any]:
    ev_key = str(event.get("event_key") or "").strip()
    if not ev_key:
        raise AppError(422, "EVENT_KEY_REQUIRED", "Provider event_key is required.")
    existing = (
        await db.execute(select(PaymentEvent).where(PaymentEvent.tenant_id == ctx.tenant_id, PaymentEvent.event_key == ev_key))
    ).scalar_one_or_none()
    if existing is not None:
        d = serialize_model(existing)
        d["deduplicated"] = True
        return ok(d)
    if str(event.get("merchant_code") or "") != MERCHANT_CODE:
        raise AppError(403, "MERCHANT_MISMATCH", "Provider event merchant does not match this business (FR-067 / SEC-17).")

    provider_ref = str(event["provider_ref"])
    amt = q_money(event["amount"], "0.0001")
    cur = str(event.get("currency") or "").upper()

    tnd: Tender | None = None
    if event.get("tender_id"):
        tnd = (await db.execute(select(Tender).where(Tender.id == uuid.UUID(str(event["tender_id"]))))).scalar_one_or_none()
    if tnd is None:
        tnd = (
            await db.execute(select(Tender).where(Tender.tenant_id == ctx.tenant_id, Tender.provider_ref == provider_ref))
        ).scalars().first()

    async def store(outcome: str, resolution: str) -> PaymentEvent:
        ev = PaymentEvent(
            tenant_id=ctx.tenant_id,
            outlet_id=tnd.outlet_id if tnd else ctx.active_outlet_id,
            created_by=ctx.user.id,
            tender_id=tnd.id if tnd else None,
            provider_ref=provider_ref,
            event_key=ev_key,
            amount=amt,
            currency=cur,
            outcome=outcome,
            resolution_code=resolution,
        )
        db.add(ev)
        await db.flush()
        return ev

    if tnd is None:
        ev = await store("unmatched", "UNMATCHED_REFERENCE")
        await db.commit()
        return ok(serialize_model(ev))

    if str(event.get("status") or "success").lower() != "success":
        if tnd.status in {"pending", "uncertain"}:
            tnd.status = "failed"
            tnd.row_version += 1
        ev = await store("failed", "PROVIDER_DECLINED")
        await db.commit()
        return ok(serialize_model(ev))

    expected = q_money(tnd.tender_currency_applied, "0.01")
    if tnd.currency != cur or expected != q_money(amt, "0.01"):
        await store("mismatch", "AMOUNT_OR_CURRENCY_MISMATCH")
        await db.commit()
        raise AppError(
            409,
            "PROVIDER_AMOUNT_OR_CURRENCY_MISMATCH",
            f"Verified provider event ({cur} {amt}) does not match tender intent ({tnd.currency} {expected}) (FR-067 / AC-067 / TS-030).",
        )

    if tnd.status == "applied":
        ev = await store("duplicate", "ALREADY_APPLIED")
        await db.commit()
        d = serialize_model(ev)
        d["deduplicated"] = True
        return ok(d)

    chk = (await db.execute(select(Check).where(Check.id == tnd.check_id).with_for_update())).scalar_one()
    tnd.provider_ref = provider_ref
    tnd.status = "verified"
    if chk.status in {"settled", "closed", "split"} or q_money(tnd.applied, "0.01") > q_money(chk.balance_due, "0.01"):
        # The guest's money arrived but the bill no longer needs it: keep it visible for finance, never hide the excess.
        tnd.row_version += 1
        closed = chk.status in {"settled", "closed", "split"}
        ev = await store("unapplied_funds", "CHECK_ALREADY_CLOSED" if closed else "BALANCE_ALREADY_COVERED")
        await db.commit()
        return ok(serialize_model(ev))

    rcp = await _apply_tender_internal(db, tnd, ctx.user.id, ctx.user.login_name)
    ev = await store("applied", "MATCHED_ONCE")
    await db.commit()
    d = serialize_model(ev)
    d["deduplicated"] = False
    d["receipt"] = serialize_model(rcp) if rcp else None
    return ok(d)


@router.post("/payment-events/{event_id}/reconcile")
async def reconcile_payment_event(
    event_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:A")),
    db: AsyncSession = Depends(get_db),
):
    """Finance records how an exception (unmatched, mismatched or unapplied money) was resolved."""
    ev = (await db.execute(select(PaymentEvent).where(PaymentEvent.id == event_id, PaymentEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ev:
        raise AppError(404, "NOT_FOUND", "Payment event not found.")
    if ev.outcome in {"applied", "verified_manually", "duplicate"}:
        raise AppError(409, "NOTHING_TO_RECONCILE", "This confirmation was matched; there is no exception to resolve.")
    before = ev.resolution_code
    ev.resolution_code = str(payload.get("resolution_code") or "RECONCILED_BY_FINANCE")[:64]
    ev.outcome = "reconciled"
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "PAYMENT_EVENT_RECONCILED", str(ev.id),
        {"before": before, "after": ev.resolution_code, "amount": str(ev.amount), "currency": ev.currency}, outlet_id=ev.outlet_id,
    )
    await db.commit()
    return ok(serialize_model(ev))


# ─── M08 Refunds (API-PAY-012..019) ────────────────────────────────────────

async def _remaining_refundable(db: AsyncSession, tender: Tender, exclude_refund_id: uuid.UUID | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(Refund.amount), 0)).where(
        Refund.tender_id == tender.id,
        Refund.status.in_(["requested", "approved", "submitted", "confirmed", "uncertain"]),
    )
    if exclude_refund_id:
        stmt = stmt.where(Refund.id != exclude_refund_id)
    prior = Decimal(str((await db.execute(stmt)).scalar_one() or 0))
    return max(Decimal("0.00"), q_money(Decimal(str(tender.applied)) - prior, "0.01"))


@router.get("/refunds")
async def list_refunds(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    tender_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Refund), Refund, ctx, outlet_id).order_by(Refund.created_at.desc())
    if tender_id:
        stmt = stmt.where(Refund.tender_id == tender_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/refunds", status_code=201)
async def create_refund(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-069 / AC-069 / SEC-20 / TS-031: Cap refund by remaining captured amount on source tender."""
    if payload.get("operation_key"):
        prior = (
            await db.execute(select(Refund).where(Refund.tenant_id == ctx.tenant_id, Refund.operation_key == str(payload["operation_key"])))
        ).scalar_one_or_none()
        if prior is not None:
            if str(prior.tender_id) != str(payload["tender_id"]) or q_money(prior.amount) != q_money(payload["amount"]):
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "This operation key was used for a different refund (SEC-13).")
            return ok(serialize_model(prior))
    tid = uuid.UUID(str(payload["tender_id"]))
    tnd = (await db.execute(select(Tender).where(Tender.id == tid, Tender.tenant_id == ctx.tenant_id).with_for_update())).scalar_one_or_none()
    if not tnd or tnd.status != "applied":
        raise AppError(409, "TENDER_NOT_CAPTURED", "Refunds require an applied/captured source tender (NFR-37).")

    amt = q_money(payload["amount"])
    reason = str(payload.get("reason") or "").strip()
    if amt <= Decimal("0") or not reason:
        raise AppError(422, "VALIDATION_ERROR", "Positive refund amount and reason are required.")

    avail = await _remaining_refundable(db, tnd)
    if amt > avail:
        raise AppError(
            409,
            "REFUND_EXCEEDS_CAPTURED_REMAINDER",
            f"Requested refund ({amt}) exceeds remaining refundable balance ({avail}) on tender {tnd.doc_no} (FR-069 / AC-069).",
            details={"available_refundable": float(avail)},
        )

    outlet = (await db.execute(select(Outlet).where(Outlet.id == tnd.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "RFD")
    rf = Refund(
        tenant_id=ctx.tenant_id,
        outlet_id=outlet.id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="requested",
        tender_id=tnd.id,
        check_id=tnd.check_id,
        requested_by=ctx.user.id,
        amount=amt,
        reason=reason,
        operation_key=str(payload.get("operation_key") or uuid.uuid4().hex),
    )
    db.add(rf)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "REFUND_REQUESTED", str(rf.id), serialize_model(rf), outlet_id=outlet.id)
    await db.commit()
    return ok(serialize_model(rf))


@router.get("/refunds/{refund_id}")
async def get_refund(
    refund_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:V")),
    db: AsyncSession = Depends(get_db),
):
    rf = (await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    return ok(serialize_model(rf))


@router.patch("/refunds/{refund_id}")
async def update_refund(
    refund_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:U")),
    db: AsyncSession = Depends(get_db),
):
    rf = (await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rf or rf.status != "requested":
        raise AppError(409, "INVALID_STATE", "Only requested refunds can be updated.")
    check_row_version(rf, payload)
    if "reason" in payload and payload["reason"]:
        rf.reason = str(payload["reason"])
    rf.row_version += 1
    await db.commit()
    return ok(serialize_model(rf))


@router.post("/refunds/{refund_id}/approve")
async def approve_refund(
    refund_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:A")),
    db: AsyncSession = Depends(get_db),
):
    """API-PAY-016 / SEC-05: Independent supervisor/finance approval for refund."""
    cached = await check_idempotency(db, ctx.tenant_id, f"refund_approve:{refund_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    rf = (await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    if rf.status != "requested":
        raise AppError(409, "INVALID_STATE", f"Refund is in '{rf.status}' state.")
    if rf.requested_by == ctx.user.id:
        raise AppError(409, "SEPARATION_OF_DUTIES", "Refund requester cannot independently approve their own refund (SEC-05).")

    rf.approved_by = ctx.user.id
    rf.status = "approved"
    rf.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "REFUND_APPROVED", str(rf.id), serialize_model(rf), outlet_id=rf.outlet_id)
    res = ok(serialize_model(rf))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"refund_approve:{refund_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/refunds/{refund_id}/submit")
async def submit_and_confirm_refund(
    refund_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PAY-017 / FR-070, FR-110, WF-12, TS-078, TS-085, EX-04:
    - Cash leaves the open drawer and is confirmed at once; a QR or card refund waits for the provider's reference.
    - Consumed ingredients are never returned to stock.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"refund_submit:{refund_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    rf = (
        await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    if rf.status == "confirmed":
        return ok(serialize_model(rf))
    if rf.status == "uncertain":
        raise AppError(409, "RECONCILE_FIRST", "The outcome of this refund is unknown; reconcile it by provider reference, do not send it again (SEC-19).")
    if rf.status not in {"approved", "submitted"}:
        raise AppError(409, "APPROVAL_REQUIRED", "Refund must be independently approved before submission.")

    tnd = (await db.execute(select(Tender).where(Tender.id == rf.tender_id))).scalar_one()
    if payload.get("simulate_uncertain") and settings.PAYMENT_TEST_MODE:
        rf.status = "uncertain"
        rf.row_version += 1
    elif tnd.method == "cash" or payload.get("provider_ref") or settings.PAYMENT_TEST_MODE:
        await _confirm_refund(db, ctx, rf, tnd, str(payload.get("provider_ref") or f"RFD-CONF-{rf.doc_no}"))
    else:
        rf.status = "submitted"
        rf.row_version += 1
    res = ok(serialize_model(rf))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"refund_submit:{refund_id}", idempotency_key, payload, res)
    await db.commit()
    return res


async def _confirm_refund(db: AsyncSession, ctx: CurrentUserContext, rf: Refund, tnd: Tender, provider_ref: str) -> None:
    """Post everything a confirmed refund changes: drawer cash, loyalty points and the accounting entry."""
    chk = (await db.execute(select(Check).where(Check.id == rf.check_id))).scalar_one()
    order = (await db.execute(select(Order).where(Order.id == chk.order_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == chk.outlet_id))).scalar_one()

    if tnd.method == "cash":
        shift = await _open_shift(db, ctx, outlet.id, tnd.currency)
        if shift is None:
            raise AppError(409, "OPEN_SHIFT_REQUIRED", f"An open {tnd.currency} shift is required to pay cash back (SEC-03).")
        db.add(
            CashEntry(
                tenant_id=ctx.tenant_id,
                outlet_id=rf.outlet_id,
                created_by=ctx.user.id,
                shift_id=shift.id,
                tender_id=tnd.id,
                # Cash goes back in the currency it was paid in, at the rate of the original payment (FR-072).
                signed_amount=-q_money(Decimal(str(rf.amount)) * Decimal(str(tnd.fx_rate_snapshot))),
                reason_code="refund",
                event_ref=f"RFD:{rf.doc_no}",
            )
        )
    rf.status = "confirmed"
    rf.provider_ref = provider_ref
    rf.row_version += 1
    await db.flush()
    await _reverse_points_for_refund(db, ctx, rf, chk)

    excl_tax, incl_tax = _pricing_parts(chk)
    total = Decimal(str(chk.total))
    liabilities = Decimal(str(chk.service)) + excl_tax + incl_tax
    liability_part = q_money(Decimal(str(rf.amount)) * liabilities / total) if total > 0 else Decimal("0")
    sales_part = q_money(rf.amount) - liability_part
    lines = [
        {"account_code": "400", "debit": sales_part, "credit": Decimal("0"), "description": f"Sales refund {rf.doc_no}"},
        {"account_code": "205", "debit": liability_part, "credit": Decimal("0"), "description": f"Tax & service refund {rf.doc_no}"},
        {
            "account_code": "101" if tnd.method == "cash" else "102",
            "debit": Decimal("0"),
            "credit": q_money(rf.amount),
            "description": f"Refund payout {rf.doc_no}",
        },
    ]
    await post_balanced_journal(
        db=db,
        tenant_id=ctx.tenant_id,
        outlet_id=rf.outlet_id,
        event_ref=f"REFUND:{rf.doc_no}",
        currency=chk.currency,
        # Dated on the day it is paid back, so a signed-off trading day does not change.
        posting_date=compute_trading_date(datetime.now(timezone.utc), outlet.zone, outlet.trading_cutoff),
        lines=[line for line in lines if line["debit"] or line["credit"]],
        created_by=ctx.user.id,
    )
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "REFUND_CONFIRMED", str(rf.id),
        {**serialize_model(rf), "source_tender": tnd.doc_no, "order_no": order.doc_no}, outlet_id=rf.outlet_id,
    )


async def _reverse_points_for_refund(db: AsyncSession, ctx: CurrentUserContext, rf: Refund, chk: Check) -> None:
    """FR-110: after each refund the guest keeps the points of what is still paid, however the refund was divided."""
    rev_key = f"loyalty:reverse:{rf.id}"
    if (await db.execute(select(PointEvent.id).where(PointEvent.event_key == rev_key))).first():
        return
    award = (
        await db.execute(select(PointEvent).where(PointEvent.check_id == chk.id, PointEvent.event_type == "award"))
    ).scalars().first()
    if award is None or Decimal(str(chk.total)) <= Decimal("0"):
        return
    rule = (await db.execute(select(LoyaltyRule).where(LoyaltyRule.id == award.rule_id))).scalar_one()
    _, incl_tax = _pricing_parts(chk)
    eligible = (
        Decimal(str(chk.subtotal)) - Decimal(str(chk.discount)) - incl_tax if rule.exclude_service_and_tax else Decimal(str(chk.total))
    )
    refunded = Decimal(
        str(
            (
                await db.execute(
                    select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.check_id == chk.id, Refund.status == "confirmed")
                )
            ).scalar_one()
        )
    )
    kept_spend = max(Decimal("0"), eligible * (Decimal(str(chk.total)) - refunded) / Decimal(str(chk.total)))
    rounding = ROUND_FLOOR if rule.rounding_mode == "floor" else ROUND_HALF_UP
    kept_points = min(award.points, int((kept_spend * Decimal(str(rule.points_per_unit))).to_integral_value(rounding=rounding)))
    already = (
        await db.execute(
            select(func.coalesce(func.sum(PointEvent.points), 0)).where(PointEvent.check_id == chk.id, PointEvent.event_type == "reverse", PointEvent.points < 0)
        )
    ).scalar_one()
    to_reverse = award.points + int(already) - kept_points
    if to_reverse <= 0:
        return
    cust = (await db.execute(select(Customer).where(Customer.id == award.customer_id).with_for_update())).scalar_one()
    if cust.merged_to is not None:
        cust = (await db.execute(select(Customer).where(Customer.id == cust.merged_to))).scalar_one()
    cust.points_balance -= to_reverse
    db.add(
        PointEvent(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            customer_id=cust.id,
            check_id=chk.id,
            points=-to_reverse,
            event_type="reverse",
            event_key=rev_key,
            rule_id=rule.id,
        )
    )


@router.post("/refunds/{refund_id}/reconcile")
async def reconcile_refund(
    refund_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:A")),
    db: AsyncSession = Depends(get_db),
):
    """SEC-19: settle a submitted or uncertain refund from the provider's own reference."""
    rf = (
        await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    if rf.status == "confirmed":
        return ok(serialize_model(rf))
    if rf.status not in {"submitted", "uncertain"}:
        raise AppError(409, "INVALID_STATE", "Only a submitted or uncertain refund can be reconciled.")
    reference = str(payload.get("provider_ref") or "").strip()
    if not reference:
        raise AppError(422, "PROVIDER_REFERENCE_REQUIRED", "Enter the provider's refund reference (SEC-19).")
    tnd = (await db.execute(select(Tender).where(Tender.id == rf.tender_id))).scalar_one()
    await _confirm_refund(db, ctx, rf, tnd, reference)
    await db.commit()
    return ok(serialize_model(rf))


@router.get("/refunds/{refund_id}/history")
async def refund_history(
    refund_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, refund_id)


# ─── M15 Shifts (API-FIN-001..005) ─────────────────────────────────────────

@router.get("/shifts")
async def list_shifts(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("fin.shifts:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Shift), Shift, ctx, outlet_id).order_by(Shift.opened_at.desc())
    if status:
        stmt = stmt.where(Shift.status == status)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/shifts/start")
async def start_shift(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("fin.shifts:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-FIN-004 / FR-003, FR-121, FR-122, TS-002, TS-057, TS-075:
    - Terminal must belong to the active/requested outlet (PP01 terminal cannot open drawer at SR01!).
    - Restrict register + currency to ONE open drawer session (USD and KHR drawers remain separate).
    - Compute outlet trading business_date using outlet zone & cutoff (04:00).
    """
    cached = await check_idempotency(db, ctx.tenant_id, "shift_start", idempotency_key, payload)
    if cached is not None:
        return cached

    tid = uuid.UUID(str(payload["terminal_id"]))
    term = (
        await db.execute(select(Terminal).where(Terminal.id == tid, Terminal.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not term or not term.enabled or term.revoked_at is not None:
        raise AppError(403, "TERMINAL_REVOKED", "Terminal is disabled or revoked (FR-004).")

    target_outlet_id = uuid.UUID(str(payload["outlet_id"])) if payload.get("outlet_id") else (ctx.active_outlet_id or term.outlet_id)
    if term.outlet_id != target_outlet_id:
        raise AppError(
            403,
            "TERMINAL_OUTLET_MISMATCH",
            "A terminal paired to one outlet cannot open a drawer shift at another outlet (FR-003 / AC-003 / TS-002).",
        )
    if target_outlet_id not in ctx.authorized_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Staff member is not authorized for this outlet.")

    currency = str(payload.get("currency") or "USD").upper()
    if q_money(payload.get("float_amount", "50.00")) < Decimal("0"):
        raise AppError(422, "INVALID_FLOAT", "The opening float cannot be negative.")
    existing = (
        await db.execute(
            select(Shift).where(
                Shift.terminal_id == term.id,
                Shift.currency == currency,
                Shift.status.in_(["open", "counted"]),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        if bool(payload.get("return_existing_on_conflict")):
            d = serialize_model(existing)
            d["already_open"] = True
            return ok(d)
        raise AppError(
            409,
            "SHIFT_ALREADY_OPEN",
            f"Terminal {term.terminal_code} already has an open {currency} drawer session (FR-121 / AC-121 / TS-057).",
            details={"shift_id": str(existing.id), "doc_no": existing.doc_no},
        )

    outlet = (await db.execute(select(Outlet).where(Outlet.id == target_outlet_id))).scalar_one()
    opened_ts = datetime.now(timezone.utc)
    bdate = compute_trading_date(opened_ts, outlet.zone, outlet.trading_cutoff)
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "SHF", period_key=str(bdate.year))

    sh = Shift(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        doc_no=doc_no,
        status="open",
        terminal_id=term.id,
        cashier_id=ctx.user.id,
        opened_at=opened_ts,
        currency=currency,
        float_amount=q_money(payload.get("float_amount", "50.00")),
        business_date=bdate,
    )
    db.add(sh)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(409, "SHIFT_ALREADY_OPEN", f"Another device has just opened the {currency} drawer of this terminal (FR-121).") from exc
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "SHIFT_STARTED", str(sh.id), serialize_model(sh), outlet_id=outlet.id)
    res = ok(serialize_model(sh))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "shift_start", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/shifts/{shift_id}")
async def get_shift(
    shift_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.shifts:V")),
    db: AsyncSession = Depends(get_db),
):
    sh = (await db.execute(select(Shift).where(Shift.id == shift_id, Shift.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sh:
        raise AppError(404, "NOT_FOUND", "Shift not found.")
    entries = (await db.execute(select(CashEntry).where(CashEntry.shift_id == sh.id).order_by(CashEntry.created_at.asc()))).scalars().all()
    closings = (await db.execute(select(Closing).where(Closing.shift_id == sh.id))).scalars().all()
    expected = Decimal(str(sh.float_amount)) + sum((Decimal(str(e.signed_amount)) for e in entries), Decimal("0"))
    d = serialize_model(sh)
    d["expected_cash"] = float(q_money(expected))
    d["cash_entries"] = [serialize_model(e) for e in entries]
    d["closings"] = [serialize_model(c) for c in closings]
    return ok(d)


@router.post("/shifts/{shift_id}/close")
async def close_shift(
    shift_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("fin.shifts:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-FIN-003 / FR-125, FR-126, AC-125, AC-126, WF-14:
    - Calculate drawer difference = counted - (float_amount + sum(cash_entries)).
    - Block unreviewed closure when difference != 0 unless independent reviewer approved closing!
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"shift_close:{shift_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    sh = (await db.execute(select(Shift).where(Shift.id == shift_id, Shift.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sh:
        raise AppError(404, "NOT_FOUND", "Shift not found.")
    if sh.status == "closed":
        return ok(serialize_model(sh))

    entries = (await db.execute(select(CashEntry).where(CashEntry.shift_id == sh.id))).scalars().all()
    expected = q_money(Decimal(str(sh.float_amount)) + sum((Decimal(str(e.signed_amount)) for e in entries), Decimal("0")))

    cls = (await db.execute(select(Closing).where(Closing.shift_id == sh.id).order_by(Closing.created_at.desc()))).scalars().first()
    if "counted" in payload and payload["counted"] is not None:
        counted = q_money(payload["counted"])
        diff = q_money(counted - expected)
        if cls is None:
            cls = Closing(
                tenant_id=ctx.tenant_id,
                outlet_id=sh.outlet_id,
                created_by=ctx.user.id,
                shift_id=sh.id,
                expected=expected,
                counted=counted,
                difference=diff,
                disposition_note=payload.get("disposition_note"),
            )
            db.add(cls)
        else:
            cls.expected = expected
            cls.counted = counted
            cls.difference = diff
            # A new count needs a new review.
            cls.reviewed_by = None
            if payload.get("disposition_note"):
                cls.disposition_note = str(payload["disposition_note"])
        sh.status = "counted"
        await db.flush()

    if cls is None:
        raise AppError(409, "CLOSING_COUNT_REQUIRED", "Counted drawer amount is required before closing shift.")

    if Decimal(str(cls.difference)) != Decimal("0.00"):
        if cls.reviewed_by is None:
            # Allow direct independent supervisor/finance sign-off if closing actor != shift cashier and disposition provided
            if ctx.user.id != sh.cashier_id and ctx.can("FIN", "approve") and (cls.disposition_note or payload.get("disposition_note")):
                cls.reviewed_by = ctx.user.id
                cls.disposition_note = str(payload.get("disposition_note") or cls.disposition_note)
            else:
                await db.commit()
                raise AppError(
                    409,
                    "VARIANCE_REVIEW_REQUIRED",
                    f"Cashier cannot close an unresolved drawer difference ({cls.difference}) without independent review (FR-126 / AC-126).",
                    details={"closing_id": str(cls.id), "expected": float(cls.expected), "counted": float(cls.counted), "difference": float(cls.difference)},
                )

    sh.status = "closed"
    sh.closed_at = datetime.now(timezone.utc)
    sh.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "SHIFT_CLOSED", str(sh.id), serialize_model(cls), outlet_id=sh.outlet_id)
    d = serialize_model(sh)
    d["closing"] = serialize_model(cls)
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"shift_close:{shift_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/shifts/{shift_id}/history")
async def shift_history(
    shift_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.shifts:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, shift_id)


# ─── M15 Cash Entries (API-FIN-006..009) ───────────────────────────────────

@router.get("/cash-entries")
async def list_cash_entries(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    shift_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("fin.cash_entries:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(CashEntry), CashEntry, ctx, outlet_id).order_by(CashEntry.created_at.desc())
    if shift_id:
        stmt = stmt.where(CashEntry.shift_id == shift_id)
    return await paginate_query(db, stmt, page, page_size)


@router.get("/cash-entries/{entry_id}")
async def get_cash_entry(
    entry_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.cash_entries:V")),
    db: AsyncSession = Depends(get_db),
):
    ce = (await db.execute(select(CashEntry).where(CashEntry.id == entry_id, CashEntry.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ce:
        raise AppError(404, "NOT_FOUND", "Cash entry not found.")
    return ok(serialize_model(ce))


@router.post("/cash-entries/record")
async def record_cash_entry(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("fin.cash_entries:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-FIN-009 / FR-123: Post signed movement for cash sale, refund, payout, paid_in, or drop."""
    cached = await check_idempotency(db, ctx.tenant_id, "cash_entry_record", idempotency_key, payload)
    if cached is not None:
        return cached
    sid = uuid.UUID(str(payload["shift_id"]))
    sh = (await db.execute(select(Shift).where(Shift.id == sid, Shift.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sh or sh.status != "open":
        raise AppError(409, "SHIFT_NOT_OPEN", "Cash entries can only be posted to an open shift.")

    reason = str(payload.get("reason_code") or "payout").lower()
    if reason not in {"payout", "drop", "paid_in"}:
        raise AppError(422, "INVALID_REASON", "Manual drawer entries are payout, drop or paid_in; sales and refunds post themselves (FR-123).")
    amt = abs(q_money(payload["signed_amount"]))
    if amt == Decimal("0"):
        raise AppError(422, "INVALID_AMOUNT", "The amount must be more than zero.")
    if reason in {"payout", "drop"}:
        in_drawer = Decimal(str(sh.float_amount)) + Decimal(
            str((await db.execute(select(func.coalesce(func.sum(CashEntry.signed_amount), 0)).where(CashEntry.shift_id == sh.id))).scalar_one())
        )
        if amt > in_drawer:
            raise AppError(409, "INSUFFICIENT_DRAWER_CASH", f"The drawer holds {q_money(in_drawer)} {sh.currency}.")
        amt = -amt

    ce = CashEntry(
        tenant_id=ctx.tenant_id,
        outlet_id=sh.outlet_id,
        created_by=ctx.user.id,
        shift_id=sh.id,
        signed_amount=amt,
        reason_code=reason,
        event_ref=str(payload.get("event_ref") or f"CASH:{uuid.uuid4().hex[:10]}"),
    )
    db.add(ce)
    await db.flush()
    res = ok(serialize_model(ce))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "cash_entry_record", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/cash-entries/{entry_id}/reverse")
async def reverse_cash_entry(
    entry_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("fin.cash_entries:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"cash_entry_rev:{entry_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    orig = (await db.execute(select(CashEntry).where(CashEntry.id == entry_id, CashEntry.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not orig:
        raise AppError(404, "NOT_FOUND", "Cash entry not found.")
    if orig.tender_id is not None or orig.reason_code not in {"payout", "drop", "paid_in"}:
        raise AppError(409, "NOT_REVERSIBLE", "Sales and refunds are corrected through an approved refund, not in the drawer.")
    sh = (await db.execute(select(Shift).where(Shift.id == orig.shift_id))).scalar_one()
    if sh.status != "open":
        raise AppError(409, "SHIFT_NOT_OPEN", "Entries of a counted or closed shift cannot be reversed.")
    done = (await db.execute(select(CashEntry.id).where(CashEntry.event_ref == f"REV:{orig.event_ref}"))).first()
    if done:
        raise AppError(409, "ALREADY_REVERSED", "This entry was already reversed.")
    rev = CashEntry(
        tenant_id=ctx.tenant_id,
        outlet_id=orig.outlet_id,
        created_by=ctx.user.id,
        shift_id=orig.shift_id,
        tender_id=orig.tender_id,
        signed_amount=-Decimal(str(orig.signed_amount)),
        reason_code="reversal",
        event_ref=f"REV:{orig.event_ref}",
    )
    db.add(rev)
    await db.flush()
    res = ok(serialize_model(rev))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"cash_entry_rev:{entry_id}", idempotency_key, payload, res)
    await db.commit()
    return res


# ─── M15 Closings (API-FIN-010..015) ───────────────────────────────────────

@router.get("/closings")
async def list_closings(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    shift_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Closing), Closing, ctx, outlet_id).order_by(Closing.created_at.desc())
    if shift_id:
        stmt = stmt.where(Closing.shift_id == shift_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/closings", status_code=201)
async def create_closing(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-125 / AC-125 / TS-059: Compute expected = float + cash_entries and difference = counted - expected."""
    sid = uuid.UUID(str(payload["shift_id"]))
    sh = (await db.execute(select(Shift).where(Shift.id == sid, Shift.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sh:
        raise AppError(404, "SHIFT_NOT_FOUND", "Shift not found.")
    if sh.status == "closed":
        raise AppError(409, "SHIFT_CLOSED", "The shift is already closed.")
    entries = (await db.execute(select(CashEntry).where(CashEntry.shift_id == sh.id))).scalars().all()
    expected = q_money(Decimal(str(sh.float_amount)) + sum((Decimal(str(e.signed_amount)) for e in entries), Decimal("0")))
    counted = q_money(payload["counted"])
    if counted < Decimal("0"):
        raise AppError(422, "INVALID_COUNT", "Counted cash cannot be negative.")
    diff = q_money(counted - expected)
    cls = Closing(
        tenant_id=ctx.tenant_id,
        outlet_id=sh.outlet_id,
        created_by=ctx.user.id,
        shift_id=sh.id,
        expected=expected,
        counted=counted,
        difference=diff,
        disposition_note=payload.get("disposition_note"),
    )
    sh.status = "counted"
    db.add(cls)
    await db.commit()
    return ok(serialize_model(cls))


@router.get("/closings/{closing_id}")
async def get_closing(
    closing_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:V")),
    db: AsyncSession = Depends(get_db),
):
    cls = (await db.execute(select(Closing).where(Closing.id == closing_id, Closing.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cls:
        raise AppError(404, "NOT_FOUND", "Closing not found.")
    return ok(serialize_model(cls))


@router.patch("/closings/{closing_id}")
async def update_closing(
    closing_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:U")),
    db: AsyncSession = Depends(get_db),
):
    cls = (await db.execute(select(Closing).where(Closing.id == closing_id, Closing.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cls:
        raise AppError(404, "NOT_FOUND", "Closing not found.")
    check_row_version(cls, payload)
    if "counted" in payload and payload["counted"] is not None:
        shift = (await db.execute(select(Shift).where(Shift.id == cls.shift_id))).scalar_one()
        if shift.status == "closed":
            raise AppError(409, "SHIFT_CLOSED", "A closed shift keeps its count.")
        cls.reviewed_by = None
        cls.counted = q_money(payload["counted"])
        cls.difference = q_money(cls.counted - Decimal(str(cls.expected)))
    if "disposition_note" in payload:
        cls.disposition_note = payload["disposition_note"]
    cls.row_version += 1
    await db.commit()
    return ok(serialize_model(cls))


@router.post("/closings/{closing_id}/review")
async def review_closing(
    closing_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:A")),
    db: AsyncSession = Depends(get_db),
):
    """API-FIN-014 / FR-126 / SEC-05: Independent supervisor/finance review of drawer difference."""
    cls = (await db.execute(select(Closing).where(Closing.id == closing_id, Closing.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cls:
        raise AppError(404, "NOT_FOUND", "Closing not found.")
    sh = (await db.execute(select(Shift).where(Shift.id == cls.shift_id))).scalar_one()
    if ctx.user.id in {sh.cashier_id, cls.created_by} and Decimal(str(cls.difference)) != Decimal("0"):
        raise AppError(409, "SEPARATION_OF_DUTIES", "Cashier cannot approve their own drawer shortage or overage (FR-126 / SEC-05).")
    cls.reviewed_by = ctx.user.id
    cls.disposition_note = str(payload.get("disposition_note") or cls.disposition_note or "Reviewed and approved")
    cls.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "CLOSING_REVIEWED", str(cls.id), serialize_model(cls), outlet_id=sh.outlet_id)
    await db.commit()
    return ok(serialize_model(cls))


@router.get("/closings/{closing_id}/history")
async def closing_history(
    closing_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, closing_id)


# ─── M15 Double-Entry Journals & Trial Balance (API-FIN-016..018) ──────────

@router.get("/journals")
async def list_journals(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    currency: str | None = None,
    event_ref: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("fin.journals:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Journal), Journal, ctx, outlet_id).order_by(Journal.posting_date.desc(), Journal.created_at.desc())
    if currency:
        stmt = stmt.where(Journal.currency == currency.upper())
    if event_ref:
        stmt = stmt.where(Journal.event_ref.ilike(f"%{event_ref}%"))
    res = await paginate_query(db, stmt, page, page_size)

    # Include live Trial Balance equality check
    totals = apply_outlet_scope(
        select(Journal.currency, func.sum(Journal.debit), func.sum(Journal.credit)), Journal, ctx, outlet_id
    ).group_by(Journal.currency)
    tb_by_cur: dict[str, dict[str, Decimal]] = {
        cur: {"debit": Decimal(str(dr or 0)), "credit": Decimal(str(cr or 0))} for cur, dr, cr in (await db.execute(totals)).all()
    }

    trial_balance = {
        cur: {
            "total_debit": float(q_money(vals["debit"])),
            "total_credit": float(q_money(vals["credit"])),
            "balanced": q_money(vals["debit"], "0.0001") == q_money(vals["credit"], "0.0001"),
        }
        for cur, vals in tb_by_cur.items()
    }
    res["trial_balance"] = trial_balance
    return res


@router.get("/journals/{journal_id}")
async def get_journal(
    journal_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("fin.journals:V")),
    db: AsyncSession = Depends(get_db),
):
    j = (await db.execute(select(Journal).where(Journal.id == journal_id, Journal.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not j:
        raise AppError(404, "NOT_FOUND", "Journal entry not found.")
    siblings = (
        await db.execute(select(Journal).where(Journal.tenant_id == ctx.tenant_id, Journal.event_ref == j.event_ref, Journal.currency == j.currency))
    ).scalars().all()
    d = serialize_model(j)
    d["event_entries"] = [serialize_model(s) for s in siblings]
    return ok(d)


@router.post("/journals/{journal_id}/export")
async def export_journal_event(
    journal_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("fin.journals:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-FIN-018 / FR-127, FR-128: Export balanced accounting event preserving stable journal IDs on replay."""
    j = (await db.execute(select(Journal).where(Journal.id == journal_id, Journal.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not j:
        raise AppError(404, "NOT_FOUND", "Journal entry not found.")
    siblings = (
        await db.execute(
            select(Journal)
            .where(Journal.tenant_id == ctx.tenant_id, Journal.event_ref == j.event_ref, Journal.currency == j.currency)
            .order_by(Journal.created_at.asc())
        )
    ).scalars().all()
    dr = sum((Decimal(str(s.debit)) for s in siblings), Decimal("0"))
    cr = sum((Decimal(str(s.credit)) for s in siblings), Decimal("0"))
    if q_money(dr, "0.0001") != q_money(cr, "0.0001"):
        raise AppError(422, "UNBALANCED_JOURNAL", "Journal event debits and credits do not balance (FR-127).")
    for s in siblings:
        s.exported = True
    await db.commit()
    return ok(
        {
            "event_ref": j.event_ref,
            "currency": j.currency,
            "total_debit": float(q_money(dr)),
            "total_credit": float(q_money(cr)),
            "balanced": True,
            "journal_ids": [str(s.id) for s in siblings],
            "entries": [serialize_model(s) for s in siblings],
        }
    )
