from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Header, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import apply_outlet_scope, check_row_version, entity_history_response, paginate_query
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
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Customer, LoyaltyRule, PointEvent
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
from app.services.pos_engine import distribute_exact_minor_units, finalize_settled_check, recalculate_check

router = APIRouter(tags=["M07 Billing, M08 Payments & M15 Finance"])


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
    outlet = (await db.execute(select(Outlet).where(Outlet.id == order.outlet_id))).scalar_one()
    chk_no = await next_document_number(db, ctx.tenant_id, outlet.code, "CHK", period_key=str(order.business_date.year))
    chk = Check(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        doc_no=chk_no,
        status="open",
        order_id=order.id,
        currency=str(payload.get("currency") or outlet.base_currency),
        parent_id=uuid.UUID(str(payload["parent_id"])) if payload.get("parent_id") else None,
        seat_no=int(payload["seat_no"]) if payload.get("seat_no") is not None else None,
    )
    db.add(chk)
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
    eval_ts = (
        datetime.fromisoformat(str(payload["at_time"]).replace("Z", "+00:00"))
        if payload.get("at_time")
        else None
    )
    apply_offers = bool(payload.get("apply_offers", True))
    await recalculate_check(db, chk, eval_time=eval_ts, apply_offers=apply_offers)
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
    else:
        if Decimal(str(chk.balance_due)) > Decimal("0") or chk.status not in {"settled", "closed"}:
            raise AppError(
                409,
                "UNSETTLED_BALANCE",
                f"Cannot close check while balance_due {chk.balance_due} remains unapplied (FR-056 / AC-056).",
            )
        chk.status = "settled"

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
    cid = uuid.UUID(str(payload["check_id"]))
    lid = uuid.UUID(str(payload["line_id"]))
    req_qty = q_qty(payload.get("quantity", 1))
    if req_qty <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Allocated quantity must be positive.")

    ol = (await db.execute(select(OrderLine).where(OrderLine.id == lid, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "LINE_NOT_FOUND", "Order line not found.")

    # Sum quantities across active leaf checks (excluding split parents!)
    leaf_checks = (
        await db.execute(
            select(Check.id).where(
                Check.order_id == ol.order_id,
                Check.status.notin_(["split", "closed"]),
            )
        )
    ).scalars().all()
    existing_alloc = (
        await db.execute(
            select(func.coalesce(func.sum(CheckLine.quantity), 0)).where(
                CheckLine.line_id == ol.id,
                CheckLine.check_id.in_(leaf_checks) if leaf_checks else False,
            )
        )
    ).scalar_one() if leaf_checks else Decimal("0")

    if Decimal(str(existing_alloc)) + req_qty > Decimal(str(ol.billable_qty)):
        raise AppError(
            409,
            "OVER_ALLOCATED_QUANTITY",
            f"Ordered line quantity ({ol.billable_qty}) is already allocated across active checks (FR-057 / TS-026).",
        )

    gross = q_money(Decimal(str(ol.unit_price)) * req_qty)
    disc = q_money(payload.get("allocated_discount", "0"))
    cl = CheckLine(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        check_id=cid,
        line_id=lid,
        quantity=req_qty,
        gross=gross,
        allocated_discount=disc,
        net=q_money(gross - disc),
    )
    db.add(cl)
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
    cl = (await db.execute(select(CheckLine).where(CheckLine.id == cl_id, CheckLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "NOT_FOUND", "Check line not found.")
    target_check_id = uuid.UUID(str(payload["target_check_id"]))
    move_qty = q_qty(payload.get("quantity", cl.quantity))
    if move_qty <= Decimal("0") or move_qty > Decimal(str(cl.quantity)):
        raise AppError(409, "OVER_ALLOCATED_QUANTITY", "Requested allocation exceeds remaining check line quantity (FR-057).")

    target_chk = (await db.execute(select(Check).where(Check.id == target_check_id))).scalar_one_or_none()
    if not target_chk or target_chk.status in {"settled", "closed"}:
        raise AppError(409, "PAID_CHECK_PROTECTED", "Cannot reassign quantities onto a settled check (FR-060).")

    ratio = move_qty / Decimal(str(cl.quantity))
    moved_gross = q_money(Decimal(str(cl.gross)) * ratio)
    moved_disc = q_money(Decimal(str(cl.allocated_discount)) * ratio)

    if move_qty == Decimal(str(cl.quantity)):
        cl.check_id = target_check_id
        cl.row_version += 1
        await db.commit()
        return ok(serialize_model(cl))

    cl.quantity = q_qty(Decimal(str(cl.quantity)) - move_qty)
    cl.gross = q_money(Decimal(str(cl.gross)) - moved_gross)
    cl.allocated_discount = q_money(Decimal(str(cl.allocated_discount)) - moved_disc)
    cl.net = q_money(cl.gross - cl.allocated_discount)
    cl.row_version += 1

    new_cl = CheckLine(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        check_id=target_check_id,
        line_id=cl.line_id,
        quantity=move_qty,
        gross=moved_gross,
        allocated_discount=moved_disc,
        net=q_money(moved_gross - moved_disc),
    )
    db.add(new_cl)
    await db.commit()
    return ok({"remaining": serialize_model(cl), "allocated": serialize_model(new_cl)})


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
    FR-033, FR-034, FR-058, FR-059, FR-060, FR-064, TS-027, TS-074:
    Split open check by equal parts ('equal', e.g., $10 / 3 -> 3.33, 3.33, 3.34),
    guest seats ('by_seat'), custom amounts ('by_amount'), or selected lines ('by_item').
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"check_split:{check_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    parent = (await db.execute(select(Check).where(Check.id == check_id, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not parent:
        raise AppError(404, "NOT_FOUND", "Check not found.")
    if parent.status != "open" or Decimal(str(parent.paid_total)) > Decimal("0"):
        raise AppError(409, "PAID_PORTION_PROTECTED", "Cannot split a check that already has settled/paid portions (FR-060).")

    if Decimal(str(parent.total)) <= Decimal("0"):
        await recalculate_check(db, parent)

    order = (await db.execute(select(Order).where(Order.id == parent.order_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == parent.outlet_id))).scalar_one()
    method = str(payload.get("split_method") or "equal")
    parent_total = q_money(parent.total)

    child_specs: list[dict[str, Any]] = []

    if method == "equal":
        parts = int(payload.get("parts", 2))
        if parts < 2 or parts > 20:
            raise AppError(422, "INVALID_PARTS", "Equal split parts must be between 2 and 20.")
        weights = [Decimal("1") for _ in range(parts)]
        shares = distribute_exact_minor_units(parent_total, weights)
        sub_shares = distribute_exact_minor_units(q_money(parent.subtotal), weights)
        disc_shares = distribute_exact_minor_units(q_money(parent.discount), weights)
        svc_shares = distribute_exact_minor_units(q_money(parent.service), weights)
        tax_shares = distribute_exact_minor_units(q_money(parent.tax), weights)
        for idx in range(parts):
            child_specs.append(
                {
                    "seat_no": idx + 1,
                    "subtotal": sub_shares[idx],
                    "discount": disc_shares[idx],
                    "service": svc_shares[idx],
                    "tax": tax_shares[idx],
                    "total": shares[idx],
                    "lines": [],
                }
            )

    elif method == "by_amount":
        raw_amounts = [q_money(a) for a in (payload.get("amounts") or [])]
        if len(raw_amounts) < 2 or sum(raw_amounts, Decimal("0.00")) != parent_total:
            raise AppError(422, "SPLIT_SUM_MISMATCH", f"Child amounts must sum exactly to {parent_total} (Section 17).")
        weights = raw_amounts
        sub_shares = distribute_exact_minor_units(q_money(parent.subtotal), weights)
        disc_shares = distribute_exact_minor_units(q_money(parent.discount), weights)
        svc_shares = distribute_exact_minor_units(q_money(parent.service), weights)
        tax_shares = distribute_exact_minor_units(q_money(parent.tax), weights)
        for idx, amt in enumerate(raw_amounts):
            child_specs.append(
                {
                    "seat_no": idx + 1,
                    "subtotal": sub_shares[idx],
                    "discount": disc_shares[idx],
                    "service": svc_shares[idx],
                    "tax": tax_shares[idx],
                    "total": amt,
                    "lines": [],
                }
            )

    elif method == "by_seat":
        if not order.session_id:
            raise AppError(422, "SESSION_REQUIRED", "Seat-based split requires a table session.")
        olines = (
            await db.execute(select(OrderLine).where(OrderLine.order_id == order.id, OrderLine.line_state != "voided"))
        ).scalars().all()
        allocs = (
            await db.execute(select(SeatAllocation).where(SeatAllocation.session_id == order.session_id))
        ).scalars().all()
        # FR-034 / AC-034: Block finish splitting if any shared item remains unallocated!
        for ol in olines:
            alloc_qty = sum((Decimal(str(a.quantity)) for a in allocs if a.line_id == ol.id), Decimal("0"))
            if alloc_qty < Decimal(str(ol.billable_qty)):
                raise AppError(
                    409,
                    "UNALLOCATED_SHARED_ITEMS",
                    "Cannot finish seat splitting while unassigned shared items remain (FR-034 / AC-034).",
                    details={"unallocated_line_id": str(ol.id), "remaining_qty": float(Decimal(str(ol.billable_qty)) - alloc_qty)},
                )
        seats = sorted({a.seat_no for a in allocs})
        ol_by_id = {ol.id: ol for ol in olines}
        seat_gross: list[Decimal] = []
        seat_lines_map: dict[int, list[tuple[OrderLine, Decimal]]] = {s: [] for s in seats}
        for s in seats:
            sg = Decimal("0.00")
            for a in [x for x in allocs if x.seat_no == s]:
                ol = ol_by_id[a.line_id]
                sg += q_money(Decimal(str(ol.unit_price)) * Decimal(str(a.quantity)))
                seat_lines_map[s].append((ol, Decimal(str(a.quantity))))
            seat_gross.append(sg)
        shares = distribute_exact_minor_units(parent_total, seat_gross)
        disc_shares = distribute_exact_minor_units(q_money(parent.discount), seat_gross)
        svc_shares = distribute_exact_minor_units(q_money(parent.service), seat_gross)
        tax_shares = distribute_exact_minor_units(q_money(parent.tax), seat_gross)
        for idx, s in enumerate(seats):
            child_specs.append(
                {
                    "seat_no": s,
                    "subtotal": seat_gross[idx],
                    "discount": disc_shares[idx],
                    "service": svc_shares[idx],
                    "tax": tax_shares[idx],
                    "total": shares[idx],
                    "lines": seat_lines_map[s],
                }
            )
    else:
        raise AppError(422, "UNSUPPORTED_SPLIT_METHOD", f"Split method '{method}' not supported.")

    created_children: list[Check] = []
    created_splits: list[Split] = []

    for idx, spec in enumerate(child_specs, start=1):
        c_no = f"{parent.doc_no}-S{idx}"
        child = Check(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            outlet_id=outlet.id,
            doc_no=c_no,
            status="open",
            order_id=order.id,
            currency=parent.currency,
            subtotal=spec["subtotal"],
            discount=spec["discount"],
            service=spec["service"],
            tax=spec["tax"],
            total=spec["total"],
            paid_total=Decimal("0.00"),
            balance_due=spec["total"],
            parent_id=parent.id,
            seat_no=spec["seat_no"],
            pricing_snapshot={"split_from": parent.doc_no, "split_method": method, "share_index": idx},
        )
        db.add(child)
        await db.flush()

        for ol_item, q_item in spec["lines"]:
            g_val = q_money(Decimal(str(ol_item.unit_price)) * q_item)
            db.add(
                CheckLine(
                    tenant_id=ctx.tenant_id,
                    created_by=ctx.user.id,
                    check_id=child.id,
                    line_id=ol_item.id,
                    quantity=q_item,
                    gross=g_val,
                    allocated_discount=Decimal("0.00"),
                    net=g_val,
                )
            )

        sp = Split(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            source_id=parent.id,
            target_id=child.id,
            split_method=method,
            amount=spec["total"],
            committed=True,
        )
        db.add(sp)
        created_children.append(child)
        created_splits.append(sp)

    parent.status = "split"
    parent.balance_due = Decimal("0.00")
    parent.row_version += 1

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
    ctx: CurrentUserContext = Depends(require_permission("bil.splits:C")),
    db: AsyncSession = Depends(get_db),
):
    sp = Split(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        source_id=uuid.UUID(str(payload["source_id"])),
        target_id=uuid.UUID(str(payload["target_id"])),
        split_method=str(payload.get("split_method") or "equal"),
        amount=q_money(payload.get("amount", 0)),
        committed=False,
    )
    db.add(sp)
    await db.commit()
    return ok(serialize_model(sp))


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
    siblings = (await db.execute(select(Check).where(Check.parent_id == sp.source_id))).scalars().all()
    if any(c.status in {"settled", "partially_paid"} or Decimal(str(c.paid_total)) > Decimal("0") for c in siblings):
        raise AppError(409, "PAID_PORTION_PROTECTED", "A settled or partially paid child check cannot be merged or reversed (FR-060 / AC-060).")

    parent = (await db.execute(select(Check).where(Check.id == sp.source_id))).scalar_one()
    for c in siblings:
        c.status = "closed"
        c.balance_due = Decimal("0.00")
    parent.status = "open"
    parent.balance_due = parent.total
    parent.row_version += 1

    all_sps = (await db.execute(select(Split).where(Split.source_id == parent.id))).scalars().all()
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
        published=bool(payload.get("published", True)),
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
        fx.rate = Decimal(str(payload["rate"]))
    fx.row_version += 1
    await db.commit()
    return ok(serialize_model(fx))


@router.post("/fx-rates/{fx_id}/publish")
async def publish_fx_rate(
    fx_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pay.fx_rates:M")),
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
    chk = (await db.execute(select(Check).where(Check.id == cid, Check.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not chk:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    if chk.status in {"settled", "closed", "split"}:
        raise AppError(409, "INVALID_STATE", "Check is already settled, split, or closed.")

    outlet = (await db.execute(select(Outlet).where(Outlet.id == chk.outlet_id))).scalar_one()
    method = str(payload.get("method") or "cash").lower()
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
        sh_stmt = select(Shift).where(Shift.outlet_id == outlet.id, Shift.status == "open")
        if method == "cash":
            sh_stmt = sh_stmt.where(Shift.currency == t_cur)
        sh = (await db.execute(sh_stmt)).scalars().first()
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
    if Decimal(str(tnd.applied)) > rem:
        tnd.applied = rem

    tnd.status = "applied"
    tnd.row_version += 1

    # FR-123, FR-124: Physical cash drawer entry ONLY for cash tenders; QR/electronic excluded from physical drawer!
    if tnd.method == "cash":
        ev_ref = f"TND:{tnd.doc_no}"
        existing_ce = (
            await db.execute(select(CashEntry).where(CashEntry.tenant_id == tnd.tenant_id, CashEntry.event_ref == ev_ref))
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
                    event_ref=ev_ref,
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
    ctx: CurrentUserContext = Depends(require_permission("pay.tenders:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"tender_auth:{tender_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    tnd = (await db.execute(select(Tender).where(Tender.id == tender_id, Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tnd:
        raise AppError(404, "NOT_FOUND", "Tender not found.")
    if tnd.status == "pending":
        tnd.status = "verified"
    if payload.get("provider_ref"):
        tnd.provider_ref = str(payload["provider_ref"])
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
    if tnd.method != "cash" and tnd.status == "pending" and not (payload.get("verified") or tnd.provider_ref):
        raise AppError(409, "PROVIDER_VERIFICATION_REQUIRED", "Non-cash tender requires verified provider callback or reference before posting (FR-065 / FR-067).")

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
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PAY-011 / FR-067, FR-068, NFR-13, TS-030, TS-071, WF-07:
    - Authenticate provider callback and match merchant, amount, and currency.
    - Deduplicate repeated callbacks by event_key (100 identical callbacks -> 1 applied tender!).
    - Reject amount/currency mismatch ($5 event cannot complete $6 QR intent!).
    - Route late callback on already-closed check into 'UNAPPLIED_FUNDS' exception queue.
    """
    ev_key = str(payload.get("event_key") or idempotency_key or "").strip()
    if not ev_key:
        raise AppError(422, "EVENT_KEY_REQUIRED", "Provider event_key is required.")

    existing = (
        await db.execute(
            select(PaymentEvent).where(PaymentEvent.tenant_id == ctx.tenant_id, PaymentEvent.event_key == ev_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        d = serialize_model(existing)
        d["deduplicated"] = True
        return ok(d)

    if payload.get("merchant_code") and str(payload["merchant_code"]) not in {"ICTBMC", str(ctx.tenant_id)}:
        raise AppError(403, "MERCHANT_MISMATCH", "Provider event merchant does not match tenant (FR-067 / SEC-17).")

    provider_ref = str(payload["provider_ref"])
    amt = q_money(payload["amount"], "0.0001")
    cur = str(payload.get("currency") or "USD").upper()

    tnd: Tender | None = None
    if payload.get("tender_id"):
        tnd = (await db.execute(select(Tender).where(Tender.id == uuid.UUID(str(payload["tender_id"])), Tender.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if tnd is None:
        tnd = (await db.execute(select(Tender).where(Tender.tenant_id == ctx.tenant_id, Tender.provider_ref == provider_ref))).scalars().first()

    if tnd is None:
        ev = PaymentEvent(
            tenant_id=ctx.tenant_id,
            outlet_id=ctx.active_outlet_id,
            created_by=ctx.user.id,
            tender_id=None,
            provider_ref=provider_ref,
            event_key=ev_key,
            amount=amt,
            currency=cur,
            outcome="unmatched",
            resolution_code="UNMATCHED_REFERENCE",
        )
        db.add(ev)
        await db.commit()
        return ok(serialize_model(ev))

    expected_amt = Decimal(str(tnd.tender_currency_applied)) if Decimal(str(tnd.tender_currency_applied)) > 0 else Decimal(str(tnd.received))
    if tnd.currency != cur or q_money(expected_amt, "0.01") != q_money(amt, "0.01"):
        raise AppError(
            409,
            "PROVIDER_AMOUNT_OR_CURRENCY_MISMATCH",
            f"Verified provider event ({cur} {amt}) does not match tender intent ({tnd.currency} {q_money(expected_amt)}) (FR-067 / AC-067 / TS-030).",
        )

    chk = (await db.execute(select(Check).where(Check.id == tnd.check_id))).scalar_one()
    if chk.status in {"settled", "closed"} and tnd.status != "applied":
        ev = PaymentEvent(
            tenant_id=ctx.tenant_id,
            outlet_id=tnd.outlet_id,
            created_by=ctx.user.id,
            tender_id=tnd.id,
            provider_ref=provider_ref,
            event_key=ev_key,
            amount=amt,
            currency=cur,
            outcome="unapplied_funds",
            resolution_code="CHECK_ALREADY_CLOSED",
        )
        db.add(ev)
        await db.commit()
        return ok(serialize_model(ev))

    tnd.provider_ref = provider_ref
    rcp = await _apply_tender_internal(db, tnd, ctx.user.id, ctx.user.login_name)

    ev = PaymentEvent(
        tenant_id=ctx.tenant_id,
        outlet_id=tnd.outlet_id,
        created_by=ctx.user.id,
        tender_id=tnd.id,
        provider_ref=provider_ref,
        event_key=ev_key,
        amount=amt,
        currency=cur,
        outcome="applied",
        resolution_code="MATCHED_ONCE",
    )
    db.add(ev)
    await db.commit()
    d = serialize_model(ev)
    d["deduplicated"] = False
    d["receipt"] = serialize_model(rcp) if rcp else None
    return ok(d)


@router.post("/payment-events/{event_id}/reconcile")
async def reconcile_payment_event(
    event_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("pay.payment_events:M")),
    db: AsyncSession = Depends(get_db),
):
    ev = (await db.execute(select(PaymentEvent).where(PaymentEvent.id == event_id, PaymentEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ev:
        raise AppError(404, "NOT_FOUND", "Payment event not found.")
    ev.resolution_code = str(payload.get("resolution_code") or "RECONCILED_BY_FINANCE")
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
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:M")),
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
    - Posts cash credit or provider credit WITHOUT returning any consumed ingredients to stock!
    - Reverses proportional loyalty points ($4 refund on $10 sale -> -4 pts, leaving 6 pts!).
    - Posts balanced refund Journal (DR 400 Menu sales / CR 101 Cash or 102 QR clearing).
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"refund_submit:{refund_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    rf = (await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    if rf.status == "confirmed":
        return ok(serialize_model(rf))
    if rf.status not in {"approved", "submitted"}:
        raise AppError(409, "APPROVAL_REQUIRED", "Refund must be independently approved before submission.")

    tnd = (await db.execute(select(Tender).where(Tender.id == rf.tender_id))).scalar_one()
    chk = (await db.execute(select(Check).where(Check.id == rf.check_id))).scalar_one()
    order = (await db.execute(select(Order).where(Order.id == chk.order_id))).scalar_one()

    if payload.get("simulate_uncertain"):
        rf.status = "uncertain"
        rf.row_version += 1
        await db.commit()
        return ok(serialize_model(rf))

    rf.status = "confirmed"
    rf.provider_ref = str(payload.get("provider_ref") or f"RFD-CONF-{rf.doc_no}")
    rf.row_version += 1

    # Cash refund reduces expected drawer cash
    if tnd.method == "cash":
        db.add(
            CashEntry(
                tenant_id=ctx.tenant_id,
                outlet_id=rf.outlet_id,
                created_by=ctx.user.id,
                shift_id=tnd.shift_id,
                tender_id=tnd.id,
                signed_amount=-q_money(rf.amount),
                reason_code="refund",
                event_ref=f"RFD:{rf.doc_no}",
            )
        )

    # FR-110 / AC-110 / TS-085: Reverse proportional loyalty points
    if order.customer_id:
        rev_key = f"loyalty:reverse:{rf.id}"
        existing_rev = (
            await db.execute(select(PointEvent).where(PointEvent.tenant_id == ctx.tenant_id, PointEvent.event_key == rev_key))
        ).scalar_one_or_none()
        if existing_rev is None:
            award_ev = (
                await db.execute(
                    select(PointEvent).where(
                        PointEvent.customer_id == order.customer_id,
                        PointEvent.check_id == chk.id,
                        PointEvent.event_type == "award",
                    )
                )
            ).scalars().first()
            if award_ev:
                rule = (await db.execute(select(LoyaltyRule).where(LoyaltyRule.id == award_ev.rule_id))).scalar_one()
                pts_to_rev = int(
                    (Decimal(str(rf.amount)) * Decimal(str(rule.points_per_unit))).to_integral_value(
                        rounding=ROUND_FLOOR if rule.rounding_mode == "floor" else ROUND_HALF_UP
                    )
                )
                if pts_to_rev > 0:
                    cust = (await db.execute(select(Customer).where(Customer.id == order.customer_id))).scalar_one_or_none()
                    if cust:
                        cust.points_balance -= pts_to_rev
                        db.add(
                            PointEvent(
                                tenant_id=ctx.tenant_id,
                                created_by=ctx.user.id,
                                customer_id=cust.id,
                                check_id=chk.id,
                                points=-pts_to_rev,
                                event_type="reverse",
                                event_key=rev_key,
                                rule_id=rule.id,
                            )
                        )

    # Balanced refund journal (EX-04)
    cr_acct = "101" if tnd.method == "cash" else "102"
    await post_balanced_journal(
        db=db,
        tenant_id=ctx.tenant_id,
        outlet_id=rf.outlet_id,
        event_ref=f"REFUND:{rf.doc_no}",
        currency=chk.currency,
        posting_date=order.business_date,
        lines=[
            {"account_code": "400", "debit": q_money(rf.amount), "credit": Decimal("0"), "description": f"Sales refund {rf.doc_no}"},
            {"account_code": cr_acct, "debit": Decimal("0"), "credit": q_money(rf.amount), "description": f"Refund payout {rf.doc_no}"},
        ],
        created_by=ctx.user.id,
    )

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "REFUND_CONFIRMED", str(rf.id), serialize_model(rf), outlet_id=rf.outlet_id)
    res = ok(serialize_model(rf))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"refund_submit:{refund_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/refunds/{refund_id}/reconcile")
async def reconcile_refund(
    refund_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("pay.refunds:M")),
    db: AsyncSession = Depends(get_db),
):
    rf = (await db.execute(select(Refund).where(Refund.id == refund_id, Refund.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rf:
        raise AppError(404, "NOT_FOUND", "Refund not found.")
    if rf.status == "uncertain":
        rf.status = "confirmed"
    rf.row_version += 1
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
    opened_ts = (
        datetime.fromisoformat(str(payload["opened_at"]).replace("Z", "+00:00"))
        if payload.get("opened_at")
        else datetime.now(timezone.utc)
    )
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
    await db.flush()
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
            if payload.get("disposition_note"):
                cls.disposition_note = str(payload["disposition_note"])
        sh.status = "counted"
        await db.flush()

    if cls is None:
        raise AppError(409, "CLOSING_COUNT_REQUIRED", "Counted drawer amount is required before closing shift.")

    if Decimal(str(cls.difference)) != Decimal("0.00"):
        if cls.reviewed_by is None:
            # Allow direct independent supervisor/finance sign-off if closing actor != shift cashier and disposition provided
            if ctx.user.id != sh.cashier_id and (cls.disposition_note or payload.get("disposition_note")):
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
    amt = q_money(payload["signed_amount"])
    if reason in {"payout", "drop", "refund"} and amt > Decimal("0"):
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
    entries = (await db.execute(select(CashEntry).where(CashEntry.shift_id == sh.id))).scalars().all()
    expected = q_money(Decimal(str(sh.float_amount)) + sum((Decimal(str(e.signed_amount)) for e in entries), Decimal("0")))
    counted = q_money(payload["counted"])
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
    ctx: CurrentUserContext = Depends(require_permission("fin.closings:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-FIN-014 / FR-126 / SEC-05: Independent supervisor/finance review of drawer difference."""
    cls = (await db.execute(select(Closing).where(Closing.id == closing_id, Closing.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cls:
        raise AppError(404, "NOT_FOUND", "Closing not found.")
    sh = (await db.execute(select(Shift).where(Shift.id == cls.shift_id))).scalar_one()
    if Decimal(str(cls.difference)) != Decimal("0") and sh.cashier_id == ctx.user.id:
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
    all_rows = (await db.execute(apply_outlet_scope(select(Journal), Journal, ctx, outlet_id))).scalars().all()
    tb_by_cur: dict[str, dict[str, Decimal]] = {}
    for j in all_rows:
        b = tb_by_cur.setdefault(j.currency, {"debit": Decimal("0"), "credit": Decimal("0")})
        b["debit"] += Decimal(str(j.debit))
        b["credit"] += Decimal(str(j.credit))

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
