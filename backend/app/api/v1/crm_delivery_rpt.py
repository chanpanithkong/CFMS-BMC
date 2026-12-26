from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any, Literal
import uuid
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Body, Depends, File, Form, Header, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import apply_outlet_scope, check_row_version, entity_history_response, paginate_query, target_outlet_id
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user, require_permission
from app.core.exceptions import AppError
from app.models.bil_pay_fin import Check, Journal, Receipt, Shift
from app.models.flr_ord_kds import Order, TableSession, Ticket
from app.models.iam_mnu_prc import Attachment, MenuItem, Outlet
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    AuditEvent,
    ChannelOrder,
    Consent,
    Customer,
    DeviceJob,
    Dispatch,
    ImportBatch,
    Ingredient,
    Location,
    Lot,
    LoyaltyRule,
    PartnerSettlement,
    PickupQueue,
    PointEvent,
    ReportRun,
)
from app.schemas.common import ok, serialize_model
from app.services.common import (
    check_idempotency,
    compute_trading_date,
    next_document_number,
    post_balanced_journal,
    q_money,
    record_audit_event,
    save_idempotency,
)
from app.services.pdf_service import render_report_pdf
from app.services.import_service import BATCH_TYPES, commit_rows, validate_rows
from app.services.partner_orders import create_internal_order, map_partner_order
from app.services.pos_engine import (
    active_loyalty_rule,
    award_check_points,
    close_order_if_complete,
    current_customer,
    submit_order_to_stations,
)
from app.services.report_service import execute_report, render_report_xlsx, visible_reports
from app.services.storage_service import (
    MAX_UPLOAD_BYTES,
    content_disposition,
    generate_presigned_download_url,
    read_object_bytes,
    store_object,
    validate_upload_bytes,
)

router = APIRouter(tags=["M13 CRM, M14 Delivery, M16 Reports, Dashboard & Attachments"])


# ─── Executive Dashboard & Global Search (/dashboard, /search) ─────────────

@router.get("/dashboard")
async def get_executive_dashboard(
    outlet_id: str | None = None,
    period: Literal["today", "7d", "30d", "12m"] = "30d",
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Today's figures of the active outlet, and its sales over a period (by hour for today, by month for a year, else by day). A figure is null when the viewer has no access to its records."""
    oid = target_outlet_id(ctx, {"outlet_id": outlet_id})
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    today = compute_trading_date(datetime.now(timezone.utc), outlet.zone, outlet.trading_cutoff)
    if period == "12m":
        months = [divmod(today.year * 12 + today.month - 1 - back, 12) for back in range(11, -1, -1)]
        firsts = [date(year, month + 1, 1) for year, month in months]
        spans = [(first, following - timedelta(days=1)) for first, following in zip(firsts, firsts[1:] + [today + timedelta(days=1)])]
        shift = timedelta(days=365)
    else:
        length = {"today": 1, "7d": 7}.get(period, 30)
        spans = [(day, day) for day in (today - timedelta(days=n) for n in range(length - 1, -1, -1))]
        shift = timedelta(days=length)
    start = spans[0][0]

    async def count(model: Any, module: str, *criteria: Any) -> int | None:
        if not ctx.can(module, "view"):
            return None
        return int((await db.execute(select(func.count()).select_from(model).where(model.outlet_id == oid, *criteria))).scalar_one())

    kpis: dict[str, Any] = {
        "net_sales_usd": None,
        "settled_checks": None,
        "active_orders": await count(Order, "ORD", Order.status.in_(["open", "submitted"])),
        "active_kds_tickets": await count(Ticket, "KDS", Ticket.status.in_(["queued", "acknowledged", "preparing"])),
        "seated_tables": await count(TableSession, "FLR", TableSession.status == "open"),
        "open_shifts": await count(Shift, "FIN", Shift.status == "open"),
        "low_stock_count": None,
    }
    data: dict[str, Any] = {"trading_date": today.isoformat(), "period": period, "kpis": kpis, "revenue_series": [], "period_totals": None, "channel_mix": [], "reorder_queue": [], "recent_collections": []}

    if ctx.can_view_bills:
        ledger = [Journal.outlet_id == oid, Journal.currency == outlet.base_currency]
        rows = (
            await db.execute(
                select(Journal.posting_date, Journal.account_code, func.sum(Journal.credit), func.sum(Journal.debit))
                .where(*ledger, Journal.posting_date.between(start - shift, today), Journal.account_code.in_(["400", "501", "502", "503"]))
                .group_by(Journal.posting_date, Journal.account_code)
            )
        ).all()
        revenue: dict[date, Decimal] = {}
        cost: dict[date, Decimal] = {}
        for day, account, credit, debit in rows:
            net = Decimal(str(credit)) - Decimal(str(debit))
            side, amount = (revenue, net) if account == "400" else (cost, -net)
            side[day] = side.get(day, Decimal("0")) + amount

        def total(side: dict[date, Decimal], first: date, last: date) -> Decimal:
            return sum((v for d, v in side.items() if first <= d <= last), Decimal("0"))

        see_cost = ctx.can_view_cost
        data["revenue_series"] = [
            {
                "date": first.isoformat(),
                "revenue": float(q_money(total(revenue, first, last))),
                "expenses": float(q_money(total(cost, first, last))) if see_cost else None,
            }
            for first, last in spans
        ]
        # Today is not over, so the comparison uses complete days only, and only if the earlier period has records.
        yesterday = today - timedelta(days=1)
        earlier = total(revenue, start - shift, yesterday - shift)
        oldest = (await db.execute(select(func.min(Journal.posting_date)).where(*ledger))).scalar_one()
        comparable = earlier > 0 and oldest is not None and oldest <= start - shift
        data["period_totals"] = {
            "revenue": float(q_money(total(revenue, start, today))),
            "expenses": float(q_money(total(cost, start, today))) if see_cost else None,
            "revenue_change_pct": round(float((total(revenue, start, yesterday) / earlier - 1) * 100), 1) if comparable else None,
        }
        if period == "today":
            data["revenue_series"], before = await _sales_by_hour(db, ledger, outlet, today, see_cost)
            now_total = total(revenue, today, today)
            data["period_totals"]["revenue_change_pct"] = round(float((now_total / before - 1) * 100), 1) if before > 0 else None
        settled = [Check.outlet_id == oid, Check.status == "settled"]
        kpis["net_sales_usd"] = float(q_money(revenue.get(today, Decimal("0"))))
        kpis["settled_checks"] = int(
            (await db.execute(select(func.count(Check.id)).join(Order, Order.id == Check.order_id).where(*settled, Order.business_date == today))).scalar_one()
        )
        mix = {"takeaway": Decimal("0"), "dine_in": Decimal("0"), "delivery": Decimal("0")}
        for channel, amount in (
            await db.execute(
                select(Order.channel, func.sum(Check.total))
                .join(Order, Order.id == Check.order_id)
                .where(*settled, Order.business_date.between(start, today))
                .group_by(Order.channel)
            )
        ).all():
            mix[channel] = Decimal(str(amount))
        data["channel_mix"] = [{"channel": k, "amount": float(q_money(v))} for k, v in mix.items()]
        receipts = (
            await db.execute(select(Receipt).where(Receipt.outlet_id == oid).order_by(Receipt.issued_at.desc()).limit(8))
        ).scalars().all()
        data["recent_collections"] = [serialize_model(r) for r in receipts]

    if ctx.can("INV", "view"):
        data["reorder_queue"] = await _reorder_queue(db, oid, today)
        kpis["low_stock_count"] = len(data["reorder_queue"])
    return ok(data)


async def _sales_by_hour(
    db: AsyncSession, ledger: list[Any], outlet: Outlet, today: date, see_cost: bool
) -> tuple[list[dict[str, Any]], Decimal]:
    """Today's sales by the clock of the outlet, from the hour before the first sale until now, and yesterday's revenue up to this time."""
    zone = ZoneInfo(outlet.zone)
    now = datetime.now(timezone.utc)
    hour, minute = (int(x) for x in outlet.trading_cutoff.split(":")[:2])
    opening = datetime(today.year, today.month, today.day, hour, minute, tzinfo=zone).astimezone(timezone.utc)
    last = max(0, int((now - opening).total_seconds() // 3600))
    revenue = [Decimal("0")] * (last + 1)
    cost = [Decimal("0")] * (last + 1)
    before = Decimal("0")
    rows = (
        await db.execute(
            select(Journal.posting_date, Journal.created_at, Journal.account_code, Journal.credit - Journal.debit).where(
                *ledger, Journal.posting_date.in_([today, today - timedelta(days=1)]), Journal.account_code.in_(["400", "501", "502", "503"])
            )
        )
    ).all()
    for day, booked, account, amount in rows:
        booked = booked if booked.tzinfo else booked.replace(tzinfo=timezone.utc)
        net = Decimal(str(amount))
        if day != today:
            if account == "400" and booked <= now - timedelta(days=1):
                before += net
            continue
        slot = min(last, max(0, int((booked - opening).total_seconds() // 3600)))
        if account == "400":
            revenue[slot] += net
        else:
            cost[slot] -= net
    first = next((n for n in range(last + 1) if revenue[n] or cost[n]), 0)
    series = [
        {
            "date": today.isoformat(),
            "hour": f"{(hour + n) % 24:02d}:{minute:02d}",
            "revenue": float(q_money(revenue[n])),
            "expenses": float(q_money(cost[n])) if see_cost else None,
        }
        for n in range(max(0, first - 1), last + 1)
    ]
    return series, before


async def _reorder_queue(db: AsyncSession, outlet_id: uuid.UUID, today: date) -> list[dict[str, Any]]:
    """FR-082: ingredients whose usable, unexpired stock is at or below the minimum."""
    available = dict(
        (
            await db.execute(
                select(Lot.ingredient_id, func.sum(Lot.current_qty))
                .join(Location, Location.id == Lot.location_id)
                .where(
                    Location.outlet_id == outlet_id,
                    Location.location_type.in_(["store", "prep"]),
                    Lot.state_code == "eligible",
                    (Lot.expiry.is_(None)) | (Lot.expiry >= today),
                )
                .group_by(Lot.ingredient_id)
            )
        ).all()
    )
    ingredients = (await db.execute(select(Ingredient).where(Ingredient.active.is_(True)).order_by(Ingredient.sku))).scalars().all()
    return [
        {
            "id": str(i.id),
            "sku": i.sku,
            "name": i.name,
            "name_km": i.name_km,
            "available": float(available.get(i.id, 0) or 0),
            "reorder_level": float(i.reorder_level),
            "base_unit": i.base_unit,
        }
        for i in ingredients
        if Decimal(str(available.get(i.id, 0) or 0)) <= Decimal(str(i.reorder_level))
    ]


@router.get("/search")
async def global_command_search(
    q: str = Query(..., min_length=1),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    results: list[dict[str, str]] = []
    if ctx.can("MNU", "view"):
        items = (
            await db.execute(
                select(MenuItem)
                .where(MenuItem.tenant_id == ctx.tenant_id, (MenuItem.label_en.ilike(f"%{q}%")) | (MenuItem.label_km.ilike(f"%{q}%")) | (MenuItem.sku.ilike(f"%{q}%")))
                .limit(5)
            )
        ).scalars().all()
        for m in items:
            results.append({"type": "Menu Item", "title": f"{m.label_en} ({m.sku})", "subtitle": m.label_km, "href": "/mnu/menu-items"})

    if ctx.can("BIL", "view"):
        rcps = (
            await db.execute(
                select(Receipt).where(Receipt.tenant_id == ctx.tenant_id, Receipt.receipt_no.ilike(f"%{q}%")).limit(5)
            )
        ).scalars().all()
        for r in rcps:
            results.append({"type": "Receipt", "title": r.receipt_no, "subtitle": f"Total {(r.snapshot or {}).get('total', '')}", "href": "/bil/receipts"})

    if ctx.can("ORD", "view"):
        ords = (
            await db.execute(
                select(Order)
                .where(Order.tenant_id == ctx.tenant_id, (Order.doc_no.ilike(f"%{q}%")) | (Order.pickup_no.ilike(f"%{q}%")))
                .limit(5)
            )
        ).scalars().all()
        for o in ords:
            results.append({"type": "Order", "title": f"{o.doc_no} · {o.pickup_no or o.channel}", "subtitle": o.status, "href": "/ord/orders"})

    if ctx.can("INV", "view"):
        ings = (
            await db.execute(
                select(Ingredient)
                .where(Ingredient.tenant_id == ctx.tenant_id, (Ingredient.name.ilike(f"%{q}%")) | (Ingredient.sku.ilike(f"%{q}%")))
                .limit(5)
            )
        ).scalars().all()
        for i in ings:
            results.append({"type": "Ingredient", "title": f"{i.name} ({i.sku})", "subtitle": i.base_unit, "href": "/inv/ingredients"})

    return ok(results)


# ─── M13 Customers, Loyalty Rules, Point Events & Consents (API-CRM-001..022)

@router.get("/customers")
async def list_customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("crm.customers:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Customer).where(Customer.tenant_id == ctx.tenant_id).order_by(Customer.created_at.desc())
    if q:
        stmt = stmt.where((Customer.name.ilike(f"%{q}%")) | (Customer.phone.ilike(f"%{q}%")) | (Customer.customer_no.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.get("/customers/{cust_id}")
async def get_customer(
    cust_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.customers:V")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Customer).where(Customer.id == cust_id, Customer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Customer not found.")
    pts = (await db.execute(select(PointEvent).where(PointEvent.customer_id == c.id).order_by(PointEvent.created_at.desc()))).scalars().all()
    cons = (await db.execute(select(Consent).where(Consent.customer_id == c.id))).scalars().all()
    d = serialize_model(c)
    d["point_events"] = [serialize_model(p) for p in pts]
    d["consents"] = [serialize_model(cs) for cs in cons]
    return ok(d)


@router.post("/customers/register")
async def register_customer(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("crm.customers:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-CRM-004 / FR-106 / AC-106 / BR-CRM-01:
    Flag possible phone duplicates for review without automatically transferring points!
    """
    cached = await check_idempotency(db, ctx.tenant_id, "customer_register", idempotency_key, payload)
    if cached is not None:
        return cached

    phone = str(payload.get("phone") or "").strip() or None
    dup_flag = False
    if phone:
        existing_phone = (
            await db.execute(select(Customer).where(Customer.tenant_id == ctx.tenant_id, Customer.phone == phone, Customer.merged_to.is_(None)))
        ).scalars().first()
        if existing_phone is not None:
            dup_flag = True

    cno = str(payload.get("customer_no") or await next_document_number(db, ctx.tenant_id, "CRM", "CUST"))
    c = Customer(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        customer_no=cno,
        name=str(payload["name"]),
        phone=phone,
        email=payload.get("email"),
        locale=str(payload.get("locale") or "en"),
        points_balance=0,
        duplicate_review_required=dup_flag,
    )
    db.add(c)
    await db.flush()
    res = ok(serialize_model(c))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "customer_register", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/customers/{cust_id}/merge")
async def merge_customers(
    cust_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.customers:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CRM-003 / FR-106: Explicit reviewed merge of duplicate customer profile into target customer."""
    source = (await db.execute(select(Customer).where(Customer.id == cust_id, Customer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    target_id = uuid.UUID(str(payload["target_customer_id"]))
    target = (await db.execute(select(Customer).where(Customer.id == target_id, Customer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not source or not target or source.id == target.id:
        raise AppError(422, "INVALID_MERGE_TARGETS", "Distinct valid source and target customer records are required.")
    if source.merged_to is not None or target.merged_to is not None:
        raise AppError(409, "ALREADY_MERGED", "One of these profiles was already merged into another.")

    target.points_balance += source.points_balance
    source.points_balance = 0
    source.merged_to = target.id
    source.duplicate_review_required = False
    target.duplicate_review_required = False
    source.row_version += 1
    target.row_version += 1

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "CUSTOMER_MERGED", str(source.id), {"merged_to": str(target.id)})
    await db.commit()
    return ok({"source": serialize_model(source), "target": serialize_model(target)})


@router.get("/customers/{cust_id}/history")
async def customer_history(
    cust_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.customers:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, cust_id)


@router.get("/loyalty-rules")
async def list_loyalty_rules(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(LoyaltyRule).where(LoyaltyRule.tenant_id == ctx.tenant_id).order_by(LoyaltyRule.version.desc())
    return await paginate_query(db, stmt, page, page_size)


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _check_loyalty_rule(rule: LoyaltyRule) -> None:
    if rule.points_per_unit <= 0 or rule.minimum_spend < 0:
        raise AppError(422, "INVALID_LOYALTY_RULE", "Points per unit must be above zero and the minimum spend cannot be negative.")
    if rule.rounding_mode not in {"floor", "nearest"}:
        raise AppError(422, "INVALID_LOYALTY_RULE", "Rounding must be 'floor' or 'nearest'.")


@router.post("/loyalty-rules", status_code=201)
async def create_loyalty_rule(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:C")),
    db: AsyncSession = Depends(get_db),
):
    max_v = (await db.execute(select(func.coalesce(func.max(LoyaltyRule.version), 0)).where(LoyaltyRule.tenant_id == ctx.tenant_id))).scalar_one()
    lr = LoyaltyRule(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        name=str(payload.get("name") or f"Loyalty Rule v{int(max_v) + 1}"),
        points_per_unit=Decimal(str(payload.get("points_per_unit", "1"))),
        minimum_spend=q_money(payload.get("minimum_spend", "1")),
        exclude_service_and_tax=bool(payload.get("exclude_service_and_tax", True)),
        rounding_mode=str(payload.get("rounding_mode") or "floor"),
        version=int(max_v) + 1,
        effective_at=_parse_time(payload.get("effective_at")) or datetime.now(timezone.utc),
        # Goes live through publish, after a second look (FR-107).
        published=False,
    )
    _check_loyalty_rule(lr)
    db.add(lr)
    await db.commit()
    return ok(serialize_model(lr))


@router.get("/loyalty-rules/{rule_id}")
async def get_loyalty_rule(
    rule_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:V")),
    db: AsyncSession = Depends(get_db),
):
    lr = (await db.execute(select(LoyaltyRule).where(LoyaltyRule.id == rule_id, LoyaltyRule.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lr:
        raise AppError(404, "NOT_FOUND", "Loyalty rule not found.")
    return ok(serialize_model(lr))


@router.patch("/loyalty-rules/{rule_id}")
async def update_loyalty_rule(
    rule_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:U")),
    db: AsyncSession = Depends(get_db),
):
    lr = (await db.execute(select(LoyaltyRule).where(LoyaltyRule.id == rule_id, LoyaltyRule.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lr:
        raise AppError(404, "NOT_FOUND", "Loyalty rule not found.")
    check_row_version(lr, payload)
    if lr.published:
        raise AppError(409, "RULE_PUBLISHED_IMMUTABLE", "A published program version stays as it is; create a new version (FR-107).")
    for f in ("name", "exclude_service_and_tax", "rounding_mode"):
        if f in payload and payload[f] is not None:
            setattr(lr, f, payload[f])
    if "points_per_unit" in payload and payload["points_per_unit"] is not None:
        lr.points_per_unit = Decimal(str(payload["points_per_unit"]))
    if "minimum_spend" in payload and payload["minimum_spend"] is not None:
        lr.minimum_spend = q_money(payload["minimum_spend"])
    if payload.get("effective_at"):
        lr.effective_at = _parse_time(payload["effective_at"])
    _check_loyalty_rule(lr)
    lr.row_version += 1
    await db.commit()
    return ok(serialize_model(lr))


@router.post("/loyalty-rules/{rule_id}/publish")
async def publish_loyalty_rule(
    rule_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:A")),
    db: AsyncSession = Depends(get_db),
):
    lr = (await db.execute(select(LoyaltyRule).where(LoyaltyRule.id == rule_id, LoyaltyRule.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lr:
        raise AppError(404, "NOT_FOUND", "Loyalty rule not found.")
    if lr.published:
        raise AppError(409, "INVALID_STATE", "This program version is already published.")
    now = datetime.now(timezone.utc)
    lr.published = True
    # A start in the future is kept; a sale never gets points by a rule published after it.
    lr.effective_at = max(lr.effective_at if lr.effective_at.tzinfo else lr.effective_at.replace(tzinfo=timezone.utc), now)
    lr.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "LOYALTY_RULE_PUBLISHED", str(lr.id), serialize_model(lr))
    await db.commit()
    return ok(serialize_model(lr))


@router.get("/loyalty-rules/{rule_id}/history")
async def loyalty_rule_history(
    rule_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.loyalty_rules:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, rule_id)


@router.get("/point-events")
async def list_point_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    customer_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("crm.point_events:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PointEvent).where(PointEvent.tenant_id == ctx.tenant_id).order_by(PointEvent.created_at.desc())
    if customer_id:
        stmt = stmt.where(PointEvent.customer_id == customer_id)
    return await paginate_query(db, stmt, page, page_size)


@router.get("/point-events/{pe_id}")
async def get_point_event(
    pe_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.point_events:V")),
    db: AsyncSession = Depends(get_db),
):
    pe = (await db.execute(select(PointEvent).where(PointEvent.id == pe_id, PointEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pe:
        raise AppError(404, "NOT_FOUND", "Point event not found.")
    return ok(serialize_model(pe))


@router.post("/point-events/{ref_id}/award")
async def award_points_endpoint(
    ref_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("crm.point_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CRM-014 / FR-109 / AC-109 / TS-051: points of a paid check, calculated by the program and given once."""
    check = await _paid_check(db, ref_id)
    known = (await db.execute(select(PointEvent).where(PointEvent.event_key == f"loyalty:award:{check.id}"))).scalar_one_or_none()
    if known is not None:
        return ok({**serialize_model(known), "deduplicated": True})
    order = (await db.execute(select(Order).where(Order.id == check.order_id))).scalar_one()
    customer_id = order.customer_id or (uuid.UUID(str(payload["customer_id"])) if payload.get("customer_id") else None)
    if customer_id is None or await current_customer(db, customer_id) is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    if await active_loyalty_rule(db, ctx.tenant_id) is None:
        raise AppError(409, "LOYALTY_RULE_MISSING", "No published loyalty rule exists.")
    event = await award_check_points(db, check, customer_id, ctx.user.id)
    if event is None:
        raise AppError(409, "NOT_ELIGIBLE", "This check does not reach the minimum spend of the program.")
    order.customer_id = order.customer_id or event.customer_id
    await db.commit()
    return ok(serialize_model(event))


async def _paid_check(db: AsyncSession, check_id: uuid.UUID) -> Check:
    check = (await db.execute(select(Check).where(Check.id == check_id))).scalar_one_or_none()
    if check is None:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    if check.status != "settled":
        raise AppError(409, "CHECK_NOT_SETTLED", "Points are only given for a paid check.")
    return check


@router.post("/point-events/{ref_id}/redeem")
async def redeem_points_endpoint(
    ref_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("crm.point_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-109: one redemption per check."""
    key = f"loyalty:redeem:{ref_id}"
    known = (await db.execute(select(PointEvent).where(PointEvent.event_key == key))).scalar_one_or_none()
    if known is not None:
        return ok({**serialize_model(known), "deduplicated": True})
    if (await db.execute(select(Check.id).where(Check.id == ref_id))).first() is None:
        raise AppError(404, "CHECK_NOT_FOUND", "Check not found.")
    points = int(payload["points"])
    if points <= 0:
        raise AppError(422, "INVALID_POINTS", "The points to redeem must be more than zero.")
    customer = await current_customer(db, uuid.UUID(str(payload["customer_id"])))
    if customer is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    if customer.points_balance < points:
        raise AppError(409, "INSUFFICIENT_POINTS", f"Customer has {customer.points_balance} pts, cannot redeem {points}.")
    rule = await active_loyalty_rule(db, ctx.tenant_id)
    if rule is None:
        raise AppError(409, "LOYALTY_RULE_MISSING", "No published loyalty rule exists.")
    customer.points_balance -= points
    event = PointEvent(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        customer_id=customer.id,
        check_id=ref_id,
        points=-points,
        event_type="redeem",
        event_key=key,
        rule_id=rule.id,
    )
    db.add(event)
    await db.commit()
    return ok(serialize_model(event))


@router.post("/point-events/{pe_id}/reverse")
async def reverse_point_event(
    pe_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("crm.point_events:A")),
    db: AsyncSession = Depends(get_db),
):
    """FR-110: takes back what is still left of an award or a redemption, in one correction."""
    original = (await db.execute(select(PointEvent).where(PointEvent.id == pe_id))).scalar_one_or_none()
    if not original:
        raise AppError(404, "NOT_FOUND", "Point event not found.")
    if original.event_type == "reverse":
        raise AppError(409, "INVALID_STATE", "A reversal cannot be reversed.")
    key = f"loyalty:rev:{original.id}"
    known = (await db.execute(select(PointEvent).where(PointEvent.event_key == key))).scalar_one_or_none()
    if known:
        return ok({**serialize_model(known), "deduplicated": True})
    # Refunds of the same check may have taken back a part already.
    opposite = PointEvent.points < 0 if original.points > 0 else PointEvent.points > 0
    taken = (
        await db.execute(
            select(func.coalesce(func.sum(PointEvent.points), 0)).where(
                PointEvent.check_id == original.check_id, PointEvent.event_type == "reverse", opposite
            )
        )
    ).scalar_one()
    left = original.points + int(taken)
    if left == 0:
        raise AppError(409, "ALREADY_REVERSED", "These points were already taken back.")
    amount = abs(int(payload["points"])) if payload.get("points") is not None else abs(left)
    if not 0 < amount <= abs(left):
        raise AppError(422, "INVALID_POINTS", f"At most {abs(left)} points can be reversed.")
    signed = -amount if original.points > 0 else amount
    customer = await current_customer(db, original.customer_id)
    customer.points_balance += signed
    event = PointEvent(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        customer_id=customer.id,
        check_id=original.check_id,
        points=signed,
        event_type="reverse",
        event_key=key,
        rule_id=original.rule_id,
    )
    db.add(event)
    await db.commit()
    return ok(serialize_model(event))


@router.get("/consents")
async def list_consents(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    customer_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Consent).where(Consent.tenant_id == ctx.tenant_id).order_by(Consent.changed_at.desc())
    if customer_id:
        stmt = stmt.where(Consent.customer_id == customer_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/consents", status_code=201)
async def create_consent(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-111 / AC-111: Separate pickup_notice from promotional opt-ins."""
    if payload.get("purpose", "pickup_notice") not in {"pickup_notice", "promotional"}:
        raise AppError(422, "INVALID_PURPOSE", "The purpose is either pickup_notice or promotional.")
    if (await db.execute(select(Customer.id).where(Customer.id == uuid.UUID(str(payload["customer_id"]))))).first() is None:
        raise AppError(404, "CUSTOMER_NOT_FOUND", "Customer not found.")
    cs = Consent(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        customer_id=uuid.UUID(str(payload["customer_id"])),
        purpose=str(payload.get("purpose") or "pickup_notice"),
        channel=str(payload.get("channel") or "sms"),
        allowed=bool(payload.get("allowed", True)),
        changed_at=datetime.now(timezone.utc),
        recorded_by=ctx.user.id,
    )
    db.add(cs)
    await db.commit()
    return ok(serialize_model(cs))


@router.get("/consents/{consent_id}")
async def get_consent(
    consent_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:V")),
    db: AsyncSession = Depends(get_db),
):
    """FR-112 / AC-112 / SEC-21: Verify current permission at dispatch."""
    cs = (await db.execute(select(Consent).where(Consent.id == consent_id, Consent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cs:
        raise AppError(404, "NOT_FOUND", "Consent not found.")
    d = serialize_model(cs)
    d["dispatch_permitted"] = bool(cs.allowed)
    return ok(d)


@router.patch("/consents/{consent_id}")
async def update_consent(
    consent_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:U")),
    db: AsyncSession = Depends(get_db),
):
    cs = (await db.execute(select(Consent).where(Consent.id == consent_id, Consent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cs:
        raise AppError(404, "NOT_FOUND", "Consent not found.")
    check_row_version(cs, payload)
    if "allowed" in payload and payload["allowed"] is not None:
        cs.allowed = bool(payload["allowed"])
        cs.changed_at = datetime.now(timezone.utc)
    cs.row_version += 1
    await db.commit()
    return ok(serialize_model(cs))


@router.post("/consents/{consent_id}/withdraw")
async def withdraw_consent(
    consent_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CRM-021 / FR-111, FR-112: Withdraw promotional consent without altering independent pickup_notice consent."""
    cs = (await db.execute(select(Consent).where(Consent.id == consent_id, Consent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cs:
        raise AppError(404, "NOT_FOUND", "Consent not found.")
    cs.allowed = False
    cs.changed_at = datetime.now(timezone.utc)
    cs.recorded_by = ctx.user.id
    cs.row_version += 1
    await db.commit()
    return ok(serialize_model(cs))


@router.post("/consents/check-dispatch")
async def verify_consent_for_dispatch(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:V")),
    db: AsyncSession = Depends(get_db),
):
    """FR-112 / AC-112: Suppress queued message if current consent for purpose+channel was withdrawn."""
    cid = uuid.UUID(str(payload["customer_id"]))
    purpose = str(payload.get("purpose") or "promotional")
    channel = str(payload.get("channel") or "sms")
    cs = (
        await db.execute(
            select(Consent)
            .where(Consent.tenant_id == ctx.tenant_id, Consent.customer_id == cid, Consent.purpose == purpose, Consent.channel == channel)
            .order_by(Consent.changed_at.desc())
        )
    ).scalars().first()
    allowed = bool(cs and cs.allowed)
    return ok({"customer_id": str(cid), "purpose": purpose, "channel": channel, "dispatch_permitted": allowed, "suppressed": not allowed})


@router.get("/consents/{consent_id}/history")
async def consent_history(
    consent_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("crm.consents:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, consent_id)


# ─── M14 Channel Orders, Pickup Queue, Dispatches & Partner Settlements ────

@router.get("/channel-orders")
async def list_channel_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(ChannelOrder), ChannelOrder, ctx, outlet_id).order_by(ChannelOrder.created_at.desc())
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _serialize_channel_order(r, ctx))


@router.post("/channel-orders", status_code=201)
async def create_or_ingest_channel_order(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:C")),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-113, FR-114 / AC-113, AC-114 / TS-053, TS-072:
    - One internal order per outlet, partner and partner reference, however often it arrives.
    - An order that does not fit our menu or our total waits in 'review_required' and never reaches a station.
    """
    oid = target_outlet_id(ctx, payload)
    partner = str(payload["partner_code"]).strip()
    ext_ref = str(payload["external_ref"]).strip()
    if not partner or not ext_ref:
        raise AppError(422, "PARTNER_REFERENCE_REQUIRED", "The partner and its order reference are required.")
    existing = (
        await db.execute(
            select(ChannelOrder).where(ChannelOrder.outlet_id == oid, ChannelOrder.partner_code == partner, ChannelOrder.external_ref == ext_ref)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return ok({**_serialize_channel_order(existing, ctx), "deduplicated": True})

    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    mapped = await map_partner_order(db, outlet, payload.get("items"), payload.get("total"))
    order = None if mapped.issues else await create_internal_order(db, outlet, ctx.user.id, ext_ref, mapped)
    co = ChannelOrder(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=outlet.id,
        order_id=order.id if order else None,
        partner_code=partner,
        external_ref=ext_ref,
        promised_at=_parse_time(payload.get("promised_at")) or datetime.now(timezone.utc) + timedelta(minutes=25),
        status="pending_review" if order else "review_required",
        payload={**payload, "review_notes": mapped.issues, "our_total": str(mapped.total)},
    )
    db.add(co)
    await db.commit()
    return ok({**_serialize_channel_order(co, ctx), "deduplicated": False})


def _serialize_channel_order(co: ChannelOrder, ctx: CurrentUserContext) -> dict[str, Any]:
    """SEC-22: what the partner sent may name the guest, so other roles only see the items and totals."""
    d = serialize_model(co)
    content = co.payload or {}
    d["review_notes"] = content.get("review_notes", [])
    if not ctx.can_view_delivery_pii:
        d["payload"] = {k: content[k] for k in ("items", "total", "review_notes", "our_total") if k in content}
    return d


@router.get("/channel-orders/{co_id}")
async def get_channel_order(
    co_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    co = (await db.execute(select(ChannelOrder).where(ChannelOrder.id == co_id, ChannelOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not co:
        raise AppError(404, "NOT_FOUND", "Channel order not found.")
    return ok(_serialize_channel_order(co, ctx))


@router.patch("/channel-orders/{co_id}")
async def update_channel_order(
    co_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:U")),
    db: AsyncSession = Depends(get_db),
):
    """FR-114: the review itself. Corrected items are checked again; the status only follows from that check."""
    co = (await db.execute(select(ChannelOrder).where(ChannelOrder.id == co_id))).scalar_one_or_none()
    if not co:
        raise AppError(404, "NOT_FOUND", "Channel order not found.")
    check_row_version(co, payload)
    if co.status != "review_required":
        raise AppError(409, "INVALID_STATE", "Only a partner order waiting for review can be corrected.")
    content = {**(co.payload or {}), **{k: payload[k] for k in ("items", "total") if k in payload}}
    outlet = (await db.execute(select(Outlet).where(Outlet.id == co.outlet_id))).scalar_one()
    mapped = await map_partner_order(db, outlet, content.get("items"), content.get("total"))
    if not mapped.issues:
        co.order_id = (await create_internal_order(db, outlet, ctx.user.id, co.external_ref, mapped)).id
        co.status = "pending_review"
    co.payload = {**content, "review_notes": mapped.issues, "our_total": str(mapped.total)}
    co.row_version += 1
    await db.commit()
    return ok(_serialize_channel_order(co, ctx))


@router.post("/channel-orders/{co_id}/accept")
async def accept_channel_order(
    co_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"co_accept:{co_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    co = (await db.execute(select(ChannelOrder).where(ChannelOrder.id == co_id, ChannelOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not co:
        raise AppError(404, "NOT_FOUND", "Channel order not found.")
    if co.status == "rejected":
        raise AppError(409, "INVALID_STATE", "A rejected partner order cannot be accepted.")
    if co.status == "review_required" or co.order_id is None:
        raise AppError(409, "UNMAPPED_CHANNEL_ITEMS", "Channel order has unmapped items and cannot fire tickets before mapping review (FR-114 / AC-114).")
    if co.status == "accepted":
        return ok(_serialize_channel_order(co, ctx))

    order = (await db.execute(select(Order).where(Order.id == co.order_id))).scalar_one()
    await submit_order_to_stations(db, order, ctx.user.id, ctx.user.login_name, send_key=f"partner:{co.id}")
    co.status = "accepted"
    co.row_version += 1
    res = ok(_serialize_channel_order(co, ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"co_accept:{co_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/channel-orders/{co_id}/reject")
async def reject_channel_order(
    co_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:M")),
    db: AsyncSession = Depends(get_db),
):
    co = (await db.execute(select(ChannelOrder).where(ChannelOrder.id == co_id, ChannelOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not co:
        raise AppError(404, "NOT_FOUND", "Channel order not found.")
    if co.status not in {"pending_review", "review_required"}:
        raise AppError(409, "INVALID_STATE", "Only a partner order that is not accepted yet can be rejected.")
    if co.order_id is not None:
        order = (await db.execute(select(Order).where(Order.id == co.order_id))).scalar_one()
        order.status = "cancelled"
        order.row_version += 1
    co.status = "rejected"
    co.row_version += 1
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "CHANNEL_ORDER_REJECTED", str(co.id),
        {"external_ref": co.external_ref, "reason": payload.get("reason")}, outlet_id=co.outlet_id,
    )
    await db.commit()
    return ok(_serialize_channel_order(co, ctx))


@router.get("/channel-orders/{co_id}/history")
async def channel_order_history(
    co_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.channel_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, co_id)


@router.get("/pickup-queue/public")
async def public_pickup_board(outlet_code: str = Query("PP01"), db: AsyncSession = Depends(get_db)):
    """
    FR-115, FR-116, NFR-35, SEC-23:
    Public-facing pickup display exposing ONLY public_code, counter_label, and operational state (zero guest PII or receipt secrets!).
    """
    outlet = (await db.execute(select(Outlet).where(Outlet.code == outlet_code.upper()))).scalars().first()
    if not outlet:
        return ok({"outlet_code": outlet_code, "preparing": [], "ready": []})
    rows = (
        await db.execute(
            select(PickupQueue)
            .where(PickupQueue.outlet_id == outlet.id, PickupQueue.collected_at.is_(None), PickupQueue.state.in_(["preparing", "ready"]))
            .order_by(PickupQueue.created_at.asc())
        )
    ).scalars().all()
    return ok(
        {
            "outlet_code": outlet.code,
            "outlet_name": outlet.name,
            "outlet_name_km": outlet.name_km,
            "preparing": [{"public_code": r.public_code, "counter": r.counter_label, "state": "preparing"} for r in rows if r.state == "preparing"],
            "ready": [{"public_code": r.public_code, "counter": r.counter_label, "state": "ready"} for r in rows if r.state == "ready"],
        }
    )


@router.get("/pickup-queue")
async def list_pickup_queue(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    active_only: bool = False,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:V")),
    db: AsyncSession = Depends(get_db),
):
    """FR-115 / SEC-23: Sanitize pickup queue list — expose public_code and collection timestamps without guest phone/name."""
    stmt = apply_outlet_scope(select(PickupQueue), PickupQueue, ctx, outlet_id).order_by(PickupQueue.created_at.desc())
    if active_only:
        stmt = stmt.where(PickupQueue.collected_at.is_(None))
    return await paginate_query(
        db,
        stmt,
        page,
        page_size,
        serializer=lambda r: {
            "id": str(r.id),
            "order_id": str(r.order_id),
            "outlet_id": str(r.outlet_id),
            "public_code": r.public_code,
            "counter_label": r.counter_label,
            "state": r.state,
            "ready_at": r.ready_at.isoformat() if r.ready_at else None,
            "collected_at": r.collected_at.isoformat() if r.collected_at else None,
            "row_version": r.row_version,
        },
    )


@router.post("/pickup-queue", status_code=201)
async def create_pickup_entry(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:C")),
    db: AsyncSession = Depends(get_db),
):
    order = await _order_in_progress(db, payload["order_id"])
    code = str(payload.get("public_code") or order.pickup_no or "").strip().upper()
    if not code:
        raise AppError(422, "PUBLIC_CODE_REQUIRED", "A public pickup code is required.")
    clash = (
        await db.execute(
            select(PickupQueue).where(
                PickupQueue.outlet_id == order.outlet_id,
                (PickupQueue.order_id == order.id)
                | ((PickupQueue.public_code == code) & PickupQueue.state.in_(["preparing", "ready"])),
            )
        )
    ).scalars().first()
    if clash is not None:
        raise AppError(409, "DUPLICATE_PICKUP", "This order or this code is already on the pickup board.")
    pq = PickupQueue(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=order.outlet_id,
        order_id=order.id,
        public_code=code,
        counter_label=str(payload.get("counter_label") or "Counter 1"),
        state="preparing",
    )
    db.add(pq)
    await db.commit()
    return ok({"id": str(pq.id), "public_code": pq.public_code, "counter_label": pq.counter_label, "state": pq.state, "row_version": pq.row_version})


@router.get("/pickup-queue/{pq_id}")
async def get_pickup_entry(
    pq_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:V")),
    db: AsyncSession = Depends(get_db),
):
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.id == pq_id, PickupQueue.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pq:
        raise AppError(404, "NOT_FOUND", "Pickup queue entry not found.")
    return ok(
        {
            "id": str(pq.id),
            "order_id": str(pq.order_id),
            "public_code": pq.public_code,
            "counter_label": pq.counter_label,
            "state": pq.state,
            "ready_at": pq.ready_at.isoformat() if pq.ready_at else None,
            "collected_at": pq.collected_at.isoformat() if pq.collected_at else None,
            "row_version": pq.row_version,
        }
    )


@router.patch("/pickup-queue/{pq_id}")
async def update_pickup_entry(
    pq_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:U")),
    db: AsyncSession = Depends(get_db),
):
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.id == pq_id, PickupQueue.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pq:
        raise AppError(404, "NOT_FOUND", "Pickup queue entry not found.")
    check_row_version(pq, payload)
    if "counter_label" in payload and payload["counter_label"]:
        pq.counter_label = str(payload["counter_label"])
    pq.row_version += 1
    await db.commit()
    return await get_pickup_entry(pq_id, ctx, db)


@router.post("/pickup-queue/{pq_id}/announce")
async def announce_pickup_ready(
    pq_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:M")),
    db: AsyncSession = Depends(get_db),
):
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.id == pq_id, PickupQueue.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pq:
        raise AppError(404, "NOT_FOUND", "Pickup queue entry not found.")
    if pq.state == "ready":
        return await get_pickup_entry(pq_id, ctx, db)
    if pq.state != "preparing":
        raise AppError(409, "INVALID_STATE", "Only an order in preparation can be announced.")
    await _require_kitchen_done(db, pq.order_id)
    pq.state = "ready"
    pq.ready_at = datetime.now(timezone.utc)
    pq.row_version += 1
    await db.commit()
    return await get_pickup_entry(pq_id, ctx, db)


@router.post("/pickup-queue/{pq_id}/collect")
async def collect_pickup_entry(
    pq_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-116 / AC-116: Mark collected so order is immediately removed from active ready announcements."""
    pq = (await db.execute(select(PickupQueue).where(PickupQueue.id == pq_id, PickupQueue.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pq:
        raise AppError(404, "NOT_FOUND", "Pickup queue entry not found.")
    if pq.state != "ready":
        raise AppError(409, "INVALID_STATE", "Only an order that is ready can be collected.")
    pq.row_version += 1
    order = (await db.execute(select(Order).where(Order.id == pq.order_id))).scalar_one()
    await _hand_over(db, order)
    await close_order_if_complete(db, order)
    await db.commit()
    return await get_pickup_entry(pq_id, ctx, db)


@router.get("/pickup-queue/{pq_id}/history")
async def pickup_queue_history(
    pq_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.pickup_queue:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, pq_id)


async def _order_in_progress(db: AsyncSession, order_id: Any) -> Order:
    order = (await db.execute(select(Order).where(Order.id == uuid.UUID(str(order_id))))).scalar_one_or_none()
    if order is None:
        raise AppError(404, "ORDER_NOT_FOUND", "Order not found.")
    if order.status not in {"submitted", "fulfilled"}:
        raise AppError(409, "INVALID_STATE", "The order must be sent to the stations first and must not be closed or cancelled.")
    return order


async def _require_kitchen_done(db: AsyncSession, order_id: uuid.UUID) -> None:
    waiting = (
        await db.execute(select(Ticket.id).where(Ticket.order_id == order_id, Ticket.status.in_(["queued", "acknowledged", "preparing"])).limit(1))
    ).first()
    if waiting:
        raise AppError(409, "OUTSTANDING_STATION_ITEMS", "The stations are still preparing this order (FR-041).")


async def _hand_over(db: AsyncSession, order: Order) -> None:
    """The food left the counter: with the guest or with the courier."""
    await _require_kitchen_done(db, order.id)
    now = datetime.now(timezone.utc)
    for ticket in (await db.execute(select(Ticket).where(Ticket.order_id == order.id, Ticket.status == "ready"))).scalars().all():
        ticket.status = "handed_over"
    entry = (await db.execute(select(PickupQueue).where(PickupQueue.order_id == order.id))).scalars().first()
    if entry is not None and entry.state != "collected":
        entry.state, entry.collected_at = "collected", now
    if order.status == "submitted":
        order.status = "fulfilled"
        order.row_version += 1


def _serialize_dispatch(d_obj: Dispatch, ctx: CurrentUserContext) -> dict[str, Any]:
    """FR-118 / AC-118 / SEC-22: Mask delivery_address and phone from roles lacking delivery PII authorization."""
    d = serialize_model(d_obj)
    if not ctx.can_view_delivery_pii:
        d["delivery_address"] = "[RESTRICTED]"
        d["recipient_phone"] = "[RESTRICTED]"
    return d


@router.get("/dispatches")
async def list_dispatches(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Dispatch), Dispatch, ctx, outlet_id).order_by(Dispatch.created_at.desc())
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _serialize_dispatch(r, ctx))


@router.post("/dispatches", status_code=201)
async def create_dispatch(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:C")),
    db: AsyncSession = Depends(get_db),
):
    order = await _order_in_progress(db, payload["order_id"])
    if order.channel != "delivery":
        raise AppError(422, "NOT_A_DELIVERY", "Only a delivery order can be given to a courier.")
    if not str(payload.get("delivery_address") or "").strip():
        raise AppError(422, "ADDRESS_REQUIRED", "The delivery address is required.")
    if (await db.execute(select(Dispatch.id).where(Dispatch.order_id == order.id))).first():
        raise AppError(409, "DUPLICATE_DISPATCH", "This order already has a courier dispatch.")
    outlet = (await db.execute(select(Outlet).where(Outlet.id == order.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "DSP")
    dsp = Dispatch(
        tenant_id=ctx.tenant_id,
        outlet_id=order.outlet_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="ready",
        order_id=order.id,
        courier_ref=str(payload.get("courier_ref") or "COURIER-01"),
        delivery_address=str(payload["delivery_address"]),
        recipient_phone=str(payload.get("recipient_phone") or ""),
        promised_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    db.add(dsp)
    await db.commit()
    return ok(_serialize_dispatch(dsp, ctx))


@router.get("/dispatches/{dsp_id}")
async def get_dispatch(
    dsp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:V")),
    db: AsyncSession = Depends(get_db),
):
    dsp = (await db.execute(select(Dispatch).where(Dispatch.id == dsp_id, Dispatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dsp:
        raise AppError(404, "NOT_FOUND", "Dispatch not found.")
    return ok(_serialize_dispatch(dsp, ctx))


@router.patch("/dispatches/{dsp_id}")
async def update_dispatch(
    dsp_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:U")),
    db: AsyncSession = Depends(get_db),
):
    dsp = (await db.execute(select(Dispatch).where(Dispatch.id == dsp_id, Dispatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dsp:
        raise AppError(404, "NOT_FOUND", "Dispatch not found.")
    check_row_version(dsp, payload)
    if dsp.status == "delivered":
        raise AppError(409, "INVALID_STATE", "A completed delivery can no longer be changed.")
    for f in ("courier_ref", "delivery_address", "recipient_phone"):
        if f in payload and payload[f] is not None:
            setattr(dsp, f, payload[f])
    dsp.row_version += 1
    await db.commit()
    return ok(_serialize_dispatch(dsp, ctx))


@router.post("/dispatches/{dsp_id}/release")
async def release_dispatch_to_courier(
    dsp_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-DLV-019 / FR-117 / AC-117 / TS-055: Record courier handoff ('dispatched') separately from delivery completion."""
    cached = await check_idempotency(db, ctx.tenant_id, f"dsp_release:{dsp_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    dsp = (await db.execute(select(Dispatch).where(Dispatch.id == dsp_id, Dispatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dsp:
        raise AppError(404, "NOT_FOUND", "Dispatch not found.")
    if dsp.status != "ready":
        raise AppError(409, "INVALID_STATE", "This delivery was already handed to a courier.")
    order = (await db.execute(select(Order).where(Order.id == dsp.order_id))).scalar_one()
    if order.status not in {"submitted", "fulfilled"}:
        raise AppError(409, "INVALID_STATE", "The order is not ready for a courier.")
    await _hand_over(db, order)
    if payload.get("courier_ref"):
        dsp.courier_ref = str(payload["courier_ref"])
    dsp.status = "dispatched"
    dsp.dispatched_at = datetime.now(timezone.utc)
    dsp.row_version += 1
    res = ok(_serialize_dispatch(dsp, ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"dsp_release:{dsp_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/dispatches/{dsp_id}/complete")
async def complete_dispatch_delivery(
    dsp_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-DLV-020 / FR-117 / AC-117: Delivery proof transitions dispatched -> delivered and closes order."""
    cached = await check_idempotency(db, ctx.tenant_id, f"dsp_complete:{dsp_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    dsp = (await db.execute(select(Dispatch).where(Dispatch.id == dsp_id, Dispatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not dsp or dsp.status != "dispatched":
        raise AppError(409, "INVALID_STATE", "Courier handoff must be recorded ('dispatched') before completing delivery (FR-117).")
    if not str(payload.get("proof_ref") or "").strip():
        raise AppError(422, "PROOF_REQUIRED", "Enter the delivery proof, such as the recipient's name or a photo reference (FR-117).")
    dsp.proof_ref = str(payload["proof_ref"]).strip()
    dsp.status = "delivered"
    dsp.delivered_at = datetime.now(timezone.utc)
    dsp.row_version += 1
    order = (await db.execute(select(Order).where(Order.id == dsp.order_id))).scalar_one_or_none()
    if order:
        # A partner order is paid through the partner's settlement; any other delivery closes once its bill is paid.
        by_partner = (await db.execute(select(ChannelOrder.id).where(ChannelOrder.order_id == order.id))).first()
        if by_partner and order.status == "fulfilled":
            order.status = "closed"
            order.row_version += 1
        else:
            await close_order_if_complete(db, order)
    res = ok(_serialize_dispatch(dsp, ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"dsp_complete:{dsp_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/dispatches/{dsp_id}/history")
async def dispatch_history(
    dsp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.dispatches:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, dsp_id)


@router.get("/partner-settlements")
async def list_partner_settlements(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(PartnerSettlement), PartnerSettlement, ctx, outlet_id).order_by(PartnerSettlement.created_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/partner-settlements", status_code=201)
async def create_partner_settlement(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:C")),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-119, FR-120 / AC-119, AC-120 / TS-056, TS-081 / EX-05:
    - The platform fee is kept apart from gross food sales: $20 gross less $3 fee is $17 expected.
    - Missing or short money is an exception: $16 received against $17 expected leaves $1.
    """
    co = (await db.execute(select(ChannelOrder).where(ChannelOrder.id == uuid.UUID(str(payload["channel_order_id"]))))).scalar_one_or_none()
    if not co:
        raise AppError(404, "CHANNEL_ORDER_NOT_FOUND", "Channel order not found.")
    if co.status != "accepted":
        raise AppError(409, "INVALID_STATE", "Only an accepted partner order can be settled.")
    if (await db.execute(select(PartnerSettlement.id).where(PartnerSettlement.channel_order_id == co.id))).first():
        raise AppError(409, "DUPLICATE_SETTLEMENT", "This partner order already has a settlement.")
    if co.order_id and (await db.execute(select(Check.id).where(Check.order_id == co.order_id, Check.status.in_(["settled", "split"])))).first():
        raise AppError(409, "PAID_AT_OUTLET", "This order was paid at the outlet, so the partner owes nothing for it.")
    gross, fee = q_money(payload["gross"]), q_money(payload.get("fee", 0))
    if gross <= 0 or fee < 0 or fee > gross:
        raise AppError(422, "INVALID_AMOUNT", "Gross sales must be above zero and the fee cannot exceed them.")
    outlet = (await db.execute(select(Outlet).where(Outlet.id == co.outlet_id))).scalar_one()
    ps = PartnerSettlement(
        tenant_id=ctx.tenant_id,
        outlet_id=co.outlet_id,
        created_by=ctx.user.id,
        channel_order_id=co.id,
        gross=gross,
        fee=fee,
        net=gross - fee,
        currency=str(payload.get("currency") or outlet.base_currency),
        shortage=Decimal("0"),
        status="pending",
    )
    db.add(ps)
    await db.flush()
    lines = [
        {"account_code": "103", "debit": ps.net, "credit": Decimal("0"), "description": f"Partner receivable {co.external_ref}"},
        {"account_code": "502", "debit": fee, "credit": Decimal("0"), "description": f"Platform fee {co.external_ref}"},
        {"account_code": "400", "debit": Decimal("0"), "credit": gross, "description": f"Partner gross food sales {co.external_ref}"},
    ]
    await post_balanced_journal(db, ctx.tenant_id, outlet.id, f"PARTNER:{co.external_ref}:{ps.id}", ps.currency, _today(outlet), lines, ctx.user.id)
    if payload.get("received") is not None:
        await _record_remittance(db, ctx, ps, payload["received"])
    await db.commit()
    return ok(serialize_model(ps))


def _today(outlet: Outlet) -> date:
    return compute_trading_date(datetime.now(timezone.utc), outlet.zone, outlet.trading_cutoff)


async def _record_remittance(db: AsyncSession, ctx: CurrentUserContext, ps: PartnerSettlement, value: Any) -> None:
    """Total received from the partner so far. The difference to the last entry is booked against the receivable."""
    received = q_money(value)
    before = q_money(ps.received or 0)
    if received < before or received < 0:
        raise AppError(422, "INVALID_AMOUNT", "Enter the total received so far; it cannot go down.")
    ps.received = received
    ps.shortage = max(Decimal("0.00"), q_money(ps.net) - received)
    ps.status = "reconciled" if received == q_money(ps.net) else "exception"
    if received > before:
        outlet = (await db.execute(select(Outlet).where(Outlet.id == ps.outlet_id))).scalar_one()
        amount = received - before
        await post_balanced_journal(
            db, ctx.tenant_id, outlet.id, f"PARTNER_RECEIVED:{ps.id}:{received}", ps.currency, _today(outlet),
            [
                {"account_code": "102", "debit": amount, "credit": Decimal("0"), "description": "Partner remittance"},
                {"account_code": "103", "debit": Decimal("0"), "credit": amount, "description": "Partner remittance"},
            ],
            ctx.user.id,
        )


async def _open_settlement(db: AsyncSession, ps_id: uuid.UUID) -> PartnerSettlement:
    ps = (await db.execute(select(PartnerSettlement).where(PartnerSettlement.id == ps_id).with_for_update())).scalar_one_or_none()
    if not ps:
        raise AppError(404, "NOT_FOUND", "Partner settlement not found.")
    if ps.status == "reconciled":
        raise AppError(409, "INVALID_STATE", "This settlement is already reconciled.")
    return ps


@router.get("/partner-settlements/{ps_id}")
async def get_partner_settlement(
    ps_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:V")),
    db: AsyncSession = Depends(get_db),
):
    ps = (await db.execute(select(PartnerSettlement).where(PartnerSettlement.id == ps_id, PartnerSettlement.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ps:
        raise AppError(404, "NOT_FOUND", "Partner settlement not found.")
    return ok(serialize_model(ps))


@router.patch("/partner-settlements/{ps_id}")
async def update_partner_settlement(
    ps_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:U")),
    db: AsyncSession = Depends(get_db),
):
    ps = await _open_settlement(db, ps_id)
    check_row_version(ps, payload)
    if payload.get("received") is not None:
        await _record_remittance(db, ctx, ps, payload["received"])
    ps.row_version += 1
    await db.commit()
    return ok(serialize_model(ps))


@router.post("/partner-settlements/{ps_id}/reconcile")
async def reconcile_partner_settlement(
    ps_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-120: money that did not arrive, or arrived short, stays open as an exception."""
    ps = await _open_settlement(db, ps_id)
    await _record_remittance(db, ctx, ps, payload.get("received") if payload.get("received") is not None else ps.received or 0)
    ps.row_version += 1
    await db.commit()
    return ok(serialize_model(ps))


@router.get("/partner-settlements/{ps_id}/history")
async def partner_settlement_history(
    ps_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("dlv.partner_settlements:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, ps_id)


# ─── M16 Reports, Audit Events, Imports & Device Jobs (API-RPT-001..019) ───

@router.get("/reports/catalog")
async def get_reports_catalog(ctx: CurrentUserContext = Depends(get_current_user)):
    return ok({"reports": visible_reports(ctx), "cost_visible": ctx.can_view_cost})


@router.get("/report-runs")
async def list_report_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    report_code: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rpt.report_runs:V")),
    db: AsyncSession = Depends(get_db),
):
    codes = [r["code"] for r in visible_reports(ctx)]
    stmt = select(ReportRun).where(ReportRun.report_code.in_(codes)).order_by(ReportRun.cutoff_at.desc())
    if not ctx.can_view_cost:
        stmt = stmt.where(ReportRun.requested_by == ctx.user.id)
    if report_code:
        stmt = stmt.where(ReportRun.report_code == report_code)
    # The rows themselves come with the single run, where the viewer's outlets are checked.
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: {k: v for k, v in serialize_model(r).items() if k != "snapshot"})


@router.post("/report-runs/run")
async def run_report(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    API-RPT-003 / FR-129, FR-130, SEC-29, TS-061:
    - Enforces assigned outlet scope and cost-masking policy.
    - Persists immutable snapshot + filter/cutoff evidence so earlier saved runs remain reproducible even after later refunds!
    """
    if not (ctx.can("RPT", "view") or ctx.can("RPT", "execute")):
        raise AppError(403, "PERMISSION_DENIED", "Reporting permission required.")

    rcode = str(payload.get("report_code") or "RPT-01").upper()
    oid = uuid.UUID(str(payload["outlet_id"])) if payload.get("outlet_id") else None
    d_from = date.fromisoformat(str(payload["date_from"])) if payload.get("date_from") else None
    d_to = date.fromisoformat(str(payload["date_to"])) if payload.get("date_to") else None

    result = await execute_report(db, ctx, rcode, outlet_id=oid, date_from=d_from, date_to=d_to)
    cutoff = datetime.now(timezone.utc)
    filters_doc = {
        "outlet_id": str(oid) if oid else None,
        "scoped_outlets": result["scoped_outlets"],
        "date_from": d_from.isoformat() if d_from else None,
        "date_to": d_to.isoformat() if d_to else None,
        "cost_visible": ctx.can_view_cost,
    }
    rr = ReportRun(
        tenant_id=ctx.tenant_id,
        outlet_id=oid or ctx.active_outlet_id,
        created_by=ctx.user.id,
        requested_by=ctx.user.id,
        report_code=rcode,
        filters=filters_doc,
        cutoff_at=cutoff,
        row_count=result["row_count"],
        snapshot=result,
    )
    db.add(rr)
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "REPORT_RETRIEVED",
        rcode,
        {"filters": filters_doc, "row_count": result["row_count"]},
        outlet_id=oid or ctx.active_outlet_id,
    )
    await db.commit()
    d = serialize_model(rr)
    return ok(d)


@router.get("/report-runs/{run_id}")
async def get_report_run(
    run_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.report_runs:V")),
    db: AsyncSession = Depends(get_db),
):
    rr = (await db.execute(select(ReportRun).where(ReportRun.id == run_id, ReportRun.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rr:
        raise AppError(404, "NOT_FOUND", "Report run not found.")
    mine = {o.code for o in (await db.execute(select(Outlet).where(Outlet.id.in_(ctx.scope_outlet_ids)))).scalars().all()}
    filters = rr.filters or {}
    if (
        not set(filters.get("scoped_outlets") or []) <= mine
        or (filters.get("cost_visible") and not ctx.can_view_cost)
        or rr.report_code not in {r["code"] for r in visible_reports(ctx)}
    ):
        raise AppError(403, "REPORT_FORBIDDEN", "This saved report covers outlets or costs outside your access (FR-129).")
    return ok(serialize_model(rr))


@router.get("/report-runs/{run_id}/history")
async def report_run_history(
    run_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.report_runs:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, run_id)


@router.get("/reports/{report_code}/export")
async def export_report_file(
    report_code: str,
    format: str = Query("pdf"),
    outlet_id: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not ctx.can("RPT", "export"):
        raise AppError(403, "PERMISSION_DENIED", "Report export permission required.")
    if format.lower() not in {"pdf", "xlsx", "excel"}:
        raise AppError(422, "INVALID_FORMAT", "The format is pdf or xlsx.")
    oid = uuid.UUID(outlet_id) if outlet_id else None
    df = date.fromisoformat(date_from) if date_from else None
    dt = date.fromisoformat(date_to) if date_to else None
    res = await execute_report(db, ctx, report_code.upper(), outlet_id=oid, date_from=df, date_to=dt)

    # SEC-29: who took which data out of the system.
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "REPORT_EXPORTED", res["report_code"],
        {"format": format.lower(), "outlets": res["scoped_outlets"], "date_from": date_from, "date_to": date_to, "row_count": res["row_count"]},
        outlet_id=oid or ctx.active_outlet_id,
    )
    await db.commit()

    title = f"{res['report_code']} — {res['title']}"
    subtitle = f"Outlets: {', '.join(res['scoped_outlets'])} · Cutoff: {res['cutoff_at']} · Rows: {res['row_count']}"

    if format.lower() in {"xlsx", "excel"}:
        xlsx_bytes = render_report_xlsx(title, res["columns"], res["rows"])
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{res["report_code"].lower()}.xlsx"'},
        )

    pdf_bytes = render_report_pdf(title, subtitle, res["columns"], res["rows"], summary={"Rows": res["row_count"], "Outlets": ", ".join(res["scoped_outlets"])})
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{res["report_code"].lower()}.pdf"'},
    )


@router.get("/audit-events")
async def list_audit_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    action_code: str | None = None,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rpt.audit_events:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AuditEvent).where(AuditEvent.tenant_id == ctx.tenant_id).order_by(AuditEvent.occurred_at.desc())
    if action_code:
        stmt = stmt.where(AuditEvent.action_code == action_code)
    if q:
        stmt = stmt.where((AuditEvent.actor_ref.ilike(f"%{q}%")) | (AuditEvent.action_code.ilike(f"%{q}%")) | (AuditEvent.source_ref.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.get("/audit-events/{event_id}")
async def get_audit_event(
    event_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.audit_events:V")),
    db: AsyncSession = Depends(get_db),
):
    ev = (await db.execute(select(AuditEvent).where(AuditEvent.id == event_id, AuditEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ev:
        raise AppError(404, "NOT_FOUND", "Audit event not found.")
    return ok(serialize_model(ev))


@router.post("/audit-events/{event_id}/review")
async def review_audit_event(
    event_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("rpt.audit_events:M")),
    db: AsyncSession = Depends(get_db),
):
    ev = (await db.execute(select(AuditEvent).where(AuditEvent.id == event_id, AuditEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ev:
        raise AppError(404, "NOT_FOUND", "Audit event not found.")
    if ev.reviewed_by:
        raise AppError(409, "INVALID_STATE", "This event was already reviewed.")
    if ev.actor_ref == ctx.user.login_name:
        raise AppError(403, "SELF_REVIEW_FORBIDDEN", "Someone else must review your own actions.")
    ev.reviewed_by = ctx.user.login_name
    await db.commit()
    return ok(serialize_model(ev))


# ─── M16 Staged Imports (API-RPT-008..014) ─────────────────────────────────

@router.get("/imports")
async def list_imports(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ImportBatch).where(ImportBatch.tenant_id == ctx.tenant_id).order_by(ImportBatch.created_at.desc())
    return await paginate_query(db, stmt, page, page_size)


def _import_rows(rows: Any) -> list[Any]:
    if not isinstance(rows, list) or len(rows) > 5000:
        raise AppError(422, "INVALID_ROWS", "A batch is a list of at most 5000 rows.")
    return rows


def _digest(rows: list[Any]) -> str:
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


@router.post("/imports", status_code=201)
async def create_staged_import(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:C")),
    db: AsyncSession = Depends(get_db),
):
    rows = _import_rows(payload.get("rows") or payload.get("payload"))
    btype = str(payload.get("batch_type") or "menu")
    if btype not in BATCH_TYPES:
        raise AppError(422, "INVALID_BATCH_TYPE", f"The batch type is one of: {', '.join(BATCH_TYPES)}.")
    digest = _digest(rows)
    doc_no = await next_document_number(db, ctx.tenant_id, "SYS", "IMP")
    imp = ImportBatch(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="staged",
        source_digest=digest,
        batch_type=btype,
        row_count=len(rows),
        errors=0,
        payload=rows,
    )
    db.add(imp)
    await db.commit()
    return ok(serialize_model(imp))


@router.get("/imports/{imp_id}")
async def get_import_batch(
    imp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:V")),
    db: AsyncSession = Depends(get_db),
):
    imp = (await db.execute(select(ImportBatch).where(ImportBatch.id == imp_id, ImportBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not imp:
        raise AppError(404, "NOT_FOUND", "Import batch not found.")
    return ok(serialize_model(imp))


@router.patch("/imports/{imp_id}")
async def update_import_batch(
    imp_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:U")),
    db: AsyncSession = Depends(get_db),
):
    imp = (await db.execute(select(ImportBatch).where(ImportBatch.id == imp_id, ImportBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not imp or imp.status != "staged":
        raise AppError(409, "INVALID_STATE", "Only staged import batches can be edited.")
    check_row_version(imp, payload)
    if "rows" in payload:
        imp.payload = _import_rows(payload["rows"])
        imp.row_count = len(imp.payload)
        imp.source_digest = _digest(imp.payload)
    imp.row_version += 1
    await db.commit()
    return ok(serialize_model(imp))


@router.post("/imports/{imp_id}/validate")
async def validate_import_batch(
    imp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-RPT-012 / FR-133 / AC-133 / TS-063:
    Stage menu, recipe, and inventory records and reject batches with orphan/missing ingredients!
    """
    imp = (await db.execute(select(ImportBatch).where(ImportBatch.id == imp_id, ImportBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not imp:
        raise AppError(404, "NOT_FOUND", "Import batch not found.")

    if imp.status != "staged":
        raise AppError(409, "INVALID_STATE", "Only a staged batch can be checked.")
    errs = await validate_rows(db, ctx.tenant_id, imp.batch_type, imp.payload or [])
    imp.errors = len(errs)
    imp.validation_report = errs
    imp.status = "rejected" if errs else "validated"
    imp.row_version += 1
    await db.commit()
    return ok(serialize_model(imp))


@router.post("/imports/{imp_id}/commit")
async def commit_import_batch(
    imp_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-RPT-013 / FR-133, FR-134 / AC-134 / NFR-33:
    Commit validated batch preserving stable source keys (SKU) on replay so zero duplicate master records are created!
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"imp_commit:{imp_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    imp = (await db.execute(select(ImportBatch).where(ImportBatch.id == imp_id, ImportBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not imp:
        raise AppError(404, "NOT_FOUND", "Import batch not found.")
    if imp.status == "staged":
        await validate_import_batch(imp_id, ctx, db)
        await db.refresh(imp)
    if imp.status != "validated" or imp.errors > 0:
        raise AppError(409, "IMPORT_VALIDATION_FAILED", "Import batch has validation errors and cannot be committed (FR-133 / TS-063).")

    # The records may have changed since the batch was checked.
    if await validate_rows(db, ctx.tenant_id, imp.batch_type, imp.payload):
        raise AppError(409, "IMPORT_VALIDATION_FAILED", "The records this batch refers to have changed; stage it again.")
    created_cnt, updated_cnt = await commit_rows(db, ctx.tenant_id, ctx.user.id, imp.batch_type, imp.payload)
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "IMPORT_COMMITTED", str(imp.id),
        {"batch_type": imp.batch_type, "source_digest": imp.source_digest, "created": created_cnt, "existing": updated_cnt},
    )

    imp.status = "committed"
    imp.row_version += 1
    d = serialize_model(imp)
    d["created_records"] = created_cnt
    d["updated_records"] = updated_cnt
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"imp_commit:{imp_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/imports/{imp_id}/history")
async def import_history(
    imp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.imports:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, imp_id)


# ─── M16 Device Jobs (API-RPT-015..019) ────────────────────────────────────

@router.get("/device-jobs")
async def list_device_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outcome: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rpt.device_jobs:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(DeviceJob), DeviceJob, ctx, outlet_id).order_by(DeviceJob.created_at.desc())
    if outcome:
        stmt = stmt.where(DeviceJob.outcome == outcome)
    return await paginate_query(db, stmt, page, page_size)


@router.get("/device-jobs/{job_id}")
async def get_device_job(
    job_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.device_jobs:V")),
    db: AsyncSession = Depends(get_db),
):
    job = (await db.execute(select(DeviceJob).where(DeviceJob.id == job_id, DeviceJob.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not job:
        raise AppError(404, "NOT_FOUND", "Device job not found.")
    return ok(serialize_model(job))


async def _device_job(db: AsyncSession, job_id: uuid.UUID) -> DeviceJob:
    job = (await db.execute(select(DeviceJob).where(DeviceJob.id == job_id).with_for_update())).scalar_one_or_none()
    if not job:
        raise AppError(404, "NOT_FOUND", "Device job not found.")
    if job.outcome == "acknowledged":
        raise AppError(409, "INVALID_STATE", "The device already confirmed this output; use a reprint for another copy.")
    return job


@router.post("/device-jobs/{job_id}/dispatch")
async def dispatch_device_job(
    job_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rpt.device_jobs:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-135: without an outcome the job is handed to its device. The device bridge then reports what happened with
    outcome "acknowledged" or "failed"; only that report marks the output as printed.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"job_dispatch:{job_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    job = await _device_job(db, job_id)
    outcome = payload.get("outcome")
    if outcome is None:
        if job.outcome != "queued":
            raise AppError(409, "INVALID_STATE", "This output was already sent to the device; use retry to send it again.")
        job.outcome = "sent"
    elif outcome in {"acknowledged", "failed"}:
        job.outcome = outcome
        job.acknowledged_at = datetime.now(timezone.utc) if outcome == "acknowledged" else None
    else:
        raise AppError(422, "INVALID_OUTCOME", "A device reports 'acknowledged' or 'failed'.")
    job.row_version += 1
    res = ok(serialize_model(job))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"job_dispatch:{job_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/device-jobs/{job_id}/retry")
async def retry_device_job(
    job_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rpt.device_jobs:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-RPT-018 / FR-054, FR-136 / AC-136 / TS-082: the same output once more, for the same document.
    Nothing is issued, charged or booked again.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"job_retry:{job_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    job = await _device_job(db, job_id)
    job.attempt_count += 1
    job.outcome = "queued"
    job.row_version += 1
    res = ok(serialize_model(job))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"job_retry:{job_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/device-jobs/{job_id}/history")
async def device_job_history(
    job_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rpt.device_jobs:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, job_id)


# ─── Private Artifact Attachments (SEC-004, SEC-005, SEC-24) ───────────────

# The record a file belongs to decides who may see or add it.
ATTACHMENT_MODULES = {
    "merchant_brand": "IAM",
    "general": "IAM",
    "menu_item": "MNU",
    "check": "BIL",
    "receipt": "BIL",
    "refund": "PAY",
    "goods_receipt": "PUR",
    "purchase_order": "PUR",
    "supplier": "PUR",
    "waste": "CNT",
    "count": "CNT",
    "dispatch": "DLV",
    "closing": "FIN",
}


def _may_open(att: Attachment, ctx: CurrentUserContext) -> bool:
    in_outlet = att.outlet_id is None or att.outlet_id in ctx.scope_outlet_ids
    module = ATTACHMENT_MODULES.get(att.entity_type, "IAM")
    return in_outlet and (att.created_by == ctx.user.id or ctx.can(module, "view"))


async def _attachment(db: AsyncSession, ctx: CurrentUserContext, att_id: uuid.UUID) -> Attachment:
    att = (await db.execute(select(Attachment).where(Attachment.id == att_id))).scalar_one_or_none()
    if not att or not _may_open(att, ctx):
        raise AppError(404, "NOT_FOUND", "Attachment not found.")
    return att

@router.get("/attachments")
async def list_attachments(
    entity_type: str | None = None,
    entity_id: str | None = None,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Attachment).where(Attachment.tenant_id == ctx.tenant_id).order_by(Attachment.created_at.desc())
    if entity_type:
        stmt = stmt.where(Attachment.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(Attachment.entity_id == entity_id)
    rows = (await db.execute(stmt.limit(200))).scalars().all()
    return ok([serialize_model(r) for r in rows if _may_open(r, ctx)][:50])


@router.post("/attachments", status_code=201)
async def upload_attachment(
    entity_type: str = Form("general"),
    entity_id: str = Form("default"),
    file: UploadFile = File(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """SEC-004 / SEC-24: Binary magic-byte header validation + MinIO S3 storage."""
    module = ATTACHMENT_MODULES.get(entity_type)
    if module is None:
        raise AppError(422, "INVALID_ENTITY_TYPE", "Files can only be added to a known kind of record.")
    if not any(ctx.can(module, action) for action in ("create", "update", "execute")):
        raise AppError(403, "PERMISSION_DENIED", "You cannot add files to this record.")
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    _, content_type, sha256 = validate_upload_bytes(file.filename or "upload.bin", raw)
    object_key, minio_ok = store_object(entity_type, file.filename or "upload.bin", content_type, raw)
    att = Attachment(
        tenant_id=ctx.tenant_id,
        outlet_id=ctx.active_outlet_id,
        created_by=ctx.user.id,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=file.filename or "upload.bin",
        content_type=content_type,
        object_key=object_key,
        size_bytes=len(raw),
        sha256_checksum=sha256,
    )
    db.add(att)
    await db.commit()
    d = serialize_model(att)
    d["stored_in_minio"] = minio_ok
    return ok(d)


@router.get("/attachments/{att_id}/presigned")
async def get_attachment_presigned_url(
    att_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """SEC-005 / SEC-24: Issue a 15-minute (900s) AWS SigV4 presigned URL."""
    att = await _attachment(db, ctx, att_id)
    url = generate_presigned_download_url(att.object_key, att.filename, expires_seconds=900)
    return ok(
        {
            "attachment_id": str(att.id),
            "filename": att.filename,
            "expires_seconds": 900,
            "presigned_url": url,
            "direct_download_url": f"/api/v1/attachments/{att.id}/download",
        }
    )


@router.get("/attachments/{att_id}/download")
async def download_attachment(
    att_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    att = await _attachment(db, ctx, att_id)
    data = read_object_bytes(att.object_key)
    return Response(
        content=data,
        media_type=att.content_type,
        headers={"Content-Disposition": content_disposition(att.filename), "X-Content-Type-Options": "nosniff"},
    )
