"""
The screen that faces the guest: items, total and how to pay.

The till makes a code and the display uses it once to connect. The display has no account. Its token reads one thing:
the order the till shows right now, without guest names, phones or notes. When the till falls silent, the order goes away.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
import uuid

from fastapi import APIRouter, Body, Depends, File, Header, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.billing_pay_fin import _resolve_fx_conversion
from app.api.v1.crud_helpers import target_outlet_id
from app.api.v1.front_office import _check_summaries, _line_amount
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user, require_permission
from app.core.exceptions import AppError
from app.models.bil_pay_fin import Check, Tender
from app.models.flr_ord_kds import DiningTable, Order, OrderLine, TableSession
from app.models.iam_mnu_prc import CustomerScreen, MenuItem, Outlet, Variant
from app.schemas.common import ok
from app.services.common import record_audit_event
from app.services.menu_photos import save_photo
from app.services.storage_service import MAX_UPLOAD_BYTES

router = APIRouter(tags=["Customer screen"])

CODE_LIFE = timedelta(minutes=10)
# The till repeats what it shows every 20 seconds
SHOWN_LIFE = timedelta(seconds=60)
SEEN_STEP = timedelta(seconds=10)
UNUSED_LIFE = timedelta(days=60)


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def _utc(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _recent(at: datetime | None, life: timedelta) -> bool:
    return at is not None and datetime.now(timezone.utc) - _utc(at) < life


# ─── The till ──────────────────────────────────────────────────────────────

async def _till(ctx: CurrentUserContext = Depends(get_current_user)) -> CurrentUserContext:
    if not (ctx.can("ORD", "execute") and ctx.can_view_bills):
        raise AppError(403, "PERMISSION_DENIED", "Your role cannot use a customer screen.")
    return ctx


async def _screen(db: AsyncSession, ctx: CurrentUserContext, screen_id: uuid.UUID) -> CustomerScreen:
    screen = (
        await db.execute(select(CustomerScreen).where(CustomerScreen.id == screen_id, CustomerScreen.outlet_id == target_outlet_id(ctx, {})))
    ).scalar_one_or_none()
    if screen is None:
        raise AppError(404, "SCREEN_NOT_FOUND", "This customer screen is no longer connected.")
    return screen


@router.post("/front-office/customer-screens", status_code=201)
async def add_screen(ctx: CurrentUserContext = Depends(_till), db: AsyncSession = Depends(get_db)):
    oid, now = target_outlet_id(ctx, {}), datetime.now(timezone.utc)
    await db.execute(
        delete(CustomerScreen).where(
            CustomerScreen.outlet_id == oid,
            or_(
                and_(CustomerScreen.token_hash.is_(None), CustomerScreen.code_until < now),
                CustomerScreen.last_seen_at < now - UNUSED_LIFE,
            ),
        )
    )
    code = f"{secrets.randbelow(10**8):08d}"
    screen = CustomerScreen(tenant_id=ctx.tenant_id, created_by=ctx.user.id, outlet_id=oid, code_hash=_hash(code), code_until=now + CODE_LIFE)
    db.add(screen)
    await db.commit()
    return ok({"id": str(screen.id), "code": code})


@router.get("/front-office/customer-screens/{screen_id}")
async def screen_state(screen_id: uuid.UUID, ctx: CurrentUserContext = Depends(_till), db: AsyncSession = Depends(get_db)):
    screen = await _screen(db, ctx, screen_id)
    return ok(
        {
            "connected": screen.token_hash is not None,
            "answering": _recent(screen.last_seen_at, SEEN_STEP * 3),
            "code_valid": screen.token_hash is None and datetime.now(timezone.utc) < _utc(screen.code_until),
        }
    )


@router.put("/front-office/customer-screens/{screen_id}")
async def show_on_screen(
    screen_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(_till),
    db: AsyncSession = Depends(get_db),
):
    """Only says which order to show. What it contains is read from the order itself."""
    screen = await _screen(db, ctx, screen_id)
    try:
        order_id, check_id = (uuid.UUID(str(payload[k])) if payload.get(k) else None for k in ("order_id", "check_id"))
    except ValueError:
        raise AppError(422, "VALIDATION_ERROR", "The order cannot be read.")
    if order_id and not (await db.execute(select(Order.id).where(Order.id == order_id, Order.outlet_id == screen.outlet_id))).first():
        raise AppError(404, "NOT_FOUND", "Order not found.")
    screen.order_id, screen.check_id = order_id, check_id
    screen.method = payload.get("method") if payload.get("method") in ("cash", "qr") else None
    screen.shown_at = datetime.now(timezone.utc)
    await db.commit()
    return ok({"shown": order_id is not None})


@router.delete("/front-office/customer-screens/{screen_id}")
async def remove_screen(screen_id: uuid.UUID, ctx: CurrentUserContext = Depends(_till), db: AsyncSession = Depends(get_db)):
    screen = await _screen(db, ctx, screen_id)
    if screen.token_hash:
        await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "CUSTOMER_SCREEN_REMOVED", str(screen.id), {})
    await db.delete(screen)
    await db.commit()
    return ok({"removed": True})


# ─── The KHQR picture ──────────────────────────────────────────────────────

async def _change_khqr(db: AsyncSession, ctx: CurrentUserContext, raw: bytes | None) -> dict[str, Any]:
    outlet = (await db.execute(select(Outlet).where(Outlet.id == target_outlet_id(ctx, {})))).scalar_one()
    before = outlet.khqr_picture
    outlet.khqr_picture = await run_in_threadpool(save_photo, raw, True) if raw is not None else None
    outlet.row_version += 1
    # The old picture stays stored: money may have gone to it, so it must remain possible to look at
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "KHQR_PICTURE_CHANGED" if outlet.khqr_picture else "KHQR_PICTURE_REMOVED",
        str(outlet.id),
        {"before": before, "after": outlet.khqr_picture},
        outlet_id=outlet.id,
    )
    await db.commit()
    return {"khqr_picture": outlet.khqr_picture}


@router.post("/front-office/khqr-picture")
async def upload_khqr(
    file: UploadFile = File(...),
    # Whoever changes this picture decides where the guests' money goes, so it needs the right to change outlets
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:U")),
    db: AsyncSession = Depends(get_db),
):
    return ok(await _change_khqr(db, ctx, await file.read(MAX_UPLOAD_BYTES + 1)))


@router.delete("/front-office/khqr-picture")
async def remove_khqr(ctx: CurrentUserContext = Depends(require_permission("iam.outlets:U")), db: AsyncSession = Depends(get_db)):
    return ok(await _change_khqr(db, ctx, None))


# ─── The display ───────────────────────────────────────────────────────────

@router.post("/customer-screen/connect")
async def connect(payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    screen = (
        await db.execute(select(CustomerScreen).where(CustomerScreen.code_hash == _hash(str(payload.get("code") or ""))).with_for_update())
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if screen is None or now >= _utc(screen.code_until):
        raise AppError(404, "SCREEN_CODE_WRONG", "This code is wrong or too old.")
    token = secrets.token_urlsafe(32)
    screen.token_hash, screen.code_hash, screen.last_seen_at = _hash(token), None, now
    await record_audit_event(db, screen.tenant_id, "customer_screen", "CUSTOMER_SCREEN_CONNECTED", str(screen.id), {"code_made_by": str(screen.created_by)}, outlet_id=screen.outlet_id)
    await db.commit()
    return ok({"token": token})


@router.get("/customer-screen")
async def screen_content(x_screen_token: str = Header(""), db: AsyncSession = Depends(get_db)):
    found = (
        await db.execute(
            select(CustomerScreen, Outlet).join(Outlet, Outlet.id == CustomerScreen.outlet_id).where(CustomerScreen.token_hash == _hash(x_screen_token))
        )
    ).first()
    if found is None:
        raise AppError(401, "SCREEN_NOT_CONNECTED", "This screen is not connected to a till.")
    screen, outlet = found
    if not _recent(screen.last_seen_at, SEEN_STEP):
        screen.last_seen_at = datetime.now(timezone.utc)
        await db.commit()
    try:
        rate = float((await _resolve_fx_conversion(db, outlet.tenant_id, "KHR", outlet.base_currency))[1])
    except AppError:
        rate = None
    return ok(
        {
            "outlet": {"name": outlet.name, "name_km": outlet.name_km},
            "khr_rate": rate,
            "khqr_picture": outlet.khqr_picture,
            "order": await _shown_order(db, screen) if screen.order_id and _recent(screen.shown_at, SHOWN_LIFE) else None,
        }
    )


async def _shown_order(db: AsyncSession, screen: CustomerScreen) -> dict[str, Any] | None:
    order = (await db.execute(select(Order).where(Order.id == screen.order_id, Order.outlet_id == screen.outlet_id))).scalar_one_or_none()
    if order is None or order.status == "cancelled":
        return None
    lines = (
        await db.execute(
            select(OrderLine, Variant, MenuItem)
            .join(Variant, Variant.id == OrderLine.variant_id)
            .join(MenuItem, MenuItem.id == Variant.item_id)
            .where(OrderLine.order_id == order.id, OrderLine.line_state != "voided")
            .order_by(OrderLine.created_at)
        )
    ).all()
    root = (
        await db.execute(select(Check).where(Check.order_id == order.id, Check.parent_id.is_(None)).order_by(Check.created_at.desc()))
    ).scalars().first()
    if not lines or root is None:
        return None
    share = (
        (await db.execute(select(Check).where(Check.id == screen.check_id, Check.parent_id == root.id))).scalar_one_or_none()
        if screen.check_id and screen.check_id != root.id
        else None
    )
    bill = share or root
    summary = (await _check_summaries(db, [order.id]))[order.id]
    balance = float(share.balance_due) if share else summary["balance"]
    paid = balance <= 0 and bill.status != "open"
    change = (
        await db.execute(
            select(Tender.change_amount, Tender.currency)
            .where(Tender.check_id == bill.id, Tender.method == "cash", Tender.status == "applied")
            .order_by(Tender.created_at.desc())
        )
    ).first() if paid else None
    table = (
        await db.execute(select(DiningTable.label).join(TableSession, TableSession.table_id == DiningTable.id).where(TableSession.id == order.session_id))
    ).scalar_one_or_none() if order.session_id else None
    return {
        "id": str(order.id),
        "table": table,
        "pickup_no": order.pickup_no,
        "currency": bill.currency,
        "lines": [
            {
                "id": str(line.id),
                "label_en": item.label_en,
                "label_km": item.label_km,
                "size_code": variant.size_code if variant.size_code != "STD" else None,
                "quantity": float(line.quantity),
                "options": [{"label_en": x.get("label_en"), "label_km": x.get("label_km")} for x in (line.option_snapshot or {}).get("options", [])],
                "amount": _line_amount(line),
            }
            for line, variant, item in lines
        ],
        "subtotal": float(root.subtotal),
        "discount": float(root.discount),
        "service": float(root.service),
        "tax": float(root.tax),
        "total": float(root.total),
        "is_share": share is not None,
        "bill_total": float(bill.total),
        "balance": balance,
        "part_paid": float(share.paid_total) > 0 if share else summary["paid"] > 0,
        "paid": paid,
        "method": screen.method,
        "change": {"amount": float(change[0]), "currency": change[1]} if change and change[0] > 0 else None,
    }
