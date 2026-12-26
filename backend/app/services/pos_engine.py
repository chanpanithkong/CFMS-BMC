from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any
import uuid
from zoneinfo import ZoneInfo
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.bil_pay_fin import (
    Check,
    CheckLine,
    Receipt,
    Tender,
)
from app.models.flr_ord_kds import (
    Order,
    OrderLine,
    Station,
    TableSession,
    Ticket,
    TicketItem,
)
from app.models.iam_mnu_prc import (
    Charge,
    MenuItem,
    ModifierGroup,
    Offer,
    Option,
    Outlet,
    Override,
    PriceBook,
    Variant,
)
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    Component,
    Customer,
    DeviceJob,
    Ingredient,
    Location,
    Lot,
    LoyaltyRule,
    Movement,
    PickupQueue,
    PointEvent,
    Recipe,
    UsageEvent,
)
from app.services.sold_out import is_sold_out
from app.services.common import (
    compute_trading_date,
    convert_to_base_unit,
    next_document_number,
    post_balanced_journal,
    q_money,
    q_qty,
    record_audit_event,
)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def validate_no_overlapping_price_book(db: AsyncSession, pb: PriceBook) -> None:
    """FR-020 / BR-PRC-01: Reject overlapping published rules with identical priority."""
    stmt = select(PriceBook).where(
        PriceBook.tenant_id == pb.tenant_id,
        PriceBook.outlet_id == pb.outlet_id,
        PriceBook.channel == pb.channel,
        PriceBook.currency == pb.currency,
        PriceBook.priority == pb.priority,
        PriceBook.published.is_(True),
        PriceBook.id != pb.id,
    )
    others = (await db.execute(stmt)).scalars().all()
    s1 = _as_utc(pb.valid_from)
    e1 = _as_utc(pb.valid_until)
    for o in others:
        s2 = _as_utc(o.valid_from)
        e2 = _as_utc(o.valid_until)
        # Half-open interval overlap [s1, e1) and [s2, e2)
        cond1 = e2 is None or (s1 is not None and s1 < e2)
        cond2 = e1 is None or (s2 is not None and s2 < e1)
        if cond1 and cond2:
            raise AppError(
                409,
                "OVERLAPPING_PRICE_BOOK",
                "Cannot publish overlapping price books with identical outlet, channel, currency, and priority (FR-020).",
            )


async def resolve_effective_variant_price(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    outlet_id: uuid.UUID,
    channel: str,
    currency: str,
    variant: Variant,
    at_time: datetime | None = None,
) -> Decimal:
    """FR-019 / BR-PRC-01: Resolve single effective price book by channel, outlet, and time."""
    ts = _as_utc(at_time) or datetime.now(timezone.utc)
    books = (
        await db.execute(
            select(PriceBook)
            .where(
                PriceBook.tenant_id == tenant_id,
                PriceBook.outlet_id == outlet_id,
                PriceBook.channel == channel,
                PriceBook.currency == currency,
                PriceBook.published.is_(True),
            )
            .order_by(PriceBook.priority.desc())
        )
    ).scalars().all()

    return price_from_books(books, variant, ts)


def price_from_books(books: list[PriceBook], variant: Variant, ts: datetime) -> Decimal:
    """First effective book by priority that lists the size; otherwise the price on the size itself."""
    for pb in books:
        vf = _as_utc(pb.valid_from)
        vu = _as_utc(pb.valid_until)
        if vf and ts < vf:
            continue
        if vu and ts >= vu:
            continue
        prices = pb.prices or {}
        key_id = str(variant.id)
        if key_id in prices:
            return q_money(prices[key_id], "0.0001")
        if variant.size_code in prices:
            return q_money(prices[variant.size_code], "0.0001")
    return q_money(variant.price, "0.0001")


async def validate_item_channel_availability(
    db: AsyncSession,
    menu_item: MenuItem,
    variant: Variant,
    outlet: Outlet,
    channel: str,
    at_time: datetime | None = None,
) -> None:
    """FR-010, FR-012, FR-017: Filter menu items and size choices by outlet, channel, and scheduled availability."""
    if not menu_item.active:
        raise AppError(409, "ITEM_RETIRED", f"Menu item '{menu_item.label_en}' is retired and unavailable for new orders (FR-010).")
    if not variant.available:
        raise AppError(409, "VARIANT_SOLD_OUT", f"Size '{variant.size_code}' is currently sold out (FR-012).")
    if await is_sold_out(db, outlet, menu_item, variant):
        raise AppError(409, "VARIANT_SOLD_OUT", f"'{menu_item.label_en}' ({variant.size_code}) is sold out at {outlet.code} (FR-012).")

    avail = menu_item.availability or {}
    allowed_channels = avail.get("channels")
    if allowed_channels and channel not in allowed_channels:
        raise AppError(422, "CHANNEL_UNAVAILABLE", f"Item '{menu_item.label_en}' is not available on channel '{channel}' (FR-017).")

    allowed_outlets = avail.get("outlet_codes")
    if allowed_outlets and outlet.code not in allowed_outlets:
        raise AppError(422, "OUTLET_UNAVAILABLE", f"Item '{menu_item.label_en}' is not offered at outlet {outlet.code} (FR-017).")

    if not within_daily_schedule(avail, outlet, at_time):
        raise AppError(
            422,
            "SCHEDULE_WINDOW_CLOSED",
            f"Item '{menu_item.label_en}' is only available {avail['start_time']}–{avail['end_time']} local time (FR-017 / AC-017).",
        )


def within_daily_schedule(availability: dict[str, Any], outlet: Outlet, at_time: datetime | None = None) -> bool:
    """Half-open daily window [start_time, end_time) on the outlet's clock; an end before the start runs past midnight."""
    start_hhmm = availability.get("start_time")
    end_hhmm = availability.get("end_time")
    if not (start_hhmm and end_hhmm):
        return True
    ts = _as_utc(at_time) or datetime.now(timezone.utc)
    local_t = ts.astimezone(ZoneInfo(outlet.zone or "Asia/Phnom_Penh")).strftime("%H:%M")
    if start_hhmm <= end_hhmm:
        return start_hhmm <= local_t < end_hhmm
    return local_t >= start_hhmm or local_t < end_hhmm


async def resolve_active_recipe(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    variant_id: uuid.UUID,
    at_time: datetime | None = None,
) -> Recipe | None:
    ts = _as_utc(at_time) or datetime.now(timezone.utc)
    recipes = (
        await db.execute(
            select(Recipe)
            .where(
                Recipe.tenant_id == tenant_id,
                Recipe.variant_id == variant_id,
                Recipe.status == "published",
            )
            .order_by(Recipe.revision.desc())
        )
    ).scalars().all()
    return effective_recipe(recipes, ts)


def effective_recipe(recipes: list[Recipe], ts: datetime) -> Recipe | None:
    for r in recipes:
        vf = _as_utc(r.valid_from)
        vu = _as_utc(r.valid_until)
        if vf and ts < vf:
            continue
        if vu and ts >= vu:
            continue
        return r
    return None


async def validate_and_resolve_options(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    menu_item_id: uuid.UUID,
    selected_option_ids: list[uuid.UUID],
) -> tuple[list[Option], dict[uuid.UUID, ModifierGroup]]:
    """
    FR-013, FR-014, FR-040:
    - Reject options belonging to another menu item.
    - Enforce min_choices and max_choices per modifier group.
    """
    groups = (
        await db.execute(
            select(ModifierGroup)
            .where(
                ModifierGroup.tenant_id == tenant_id,
                ModifierGroup.item_id == menu_item_id,
                ModifierGroup.published.is_(True),
            )
            .order_by(ModifierGroup.sort_order.asc())
        )
    ).scalars().all()
    group_by_id = {g.id: g for g in groups}

    chosen_options: list[Option] = []
    counts_per_group: dict[uuid.UUID, int] = {g.id: 0 for g in groups}

    for oid in selected_option_ids:
        opt = (
            await db.execute(
                select(Option).where(Option.id == oid, Option.tenant_id == tenant_id)
            )
        ).scalar_one_or_none()
        if not opt or not opt.active:
            raise AppError(422, "OPTION_UNAVAILABLE", f"Modifier option {oid} is inactive or missing.")
        if opt.group_id not in group_by_id:
            raise AppError(
                422,
                "FOREIGN_ITEM_OPTION",
                "Selected option belongs to another menu item and cannot be attached (FR-040 / AC-040).",
            )
        chosen_options.append(opt)
        counts_per_group[opt.group_id] = counts_per_group.get(opt.group_id, 0) + 1

    for g in groups:
        cnt = counts_per_group.get(g.id, 0)
        if cnt < g.min_choices or cnt > g.max_choices:
            raise AppError(
                422,
                "MODIFIER_CARDINALITY_VIOLATION",
                f"Modifier group '{g.group_name}' requires between {g.min_choices} and {g.max_choices} choice(s), got {cnt} (FR-013 / AC-013).",
                details={"group_id": str(g.id), "group_name": g.group_name, "min": g.min_choices, "max": g.max_choices},
            )

    return chosen_options, group_by_id


def distribute_exact_minor_units(total_amount: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """
    FR-058 / FR-059 / NFR-31 / TS-074:
    Distribute total_amount across items/children proportionally without losing a single $0.01 minor unit.
    Example: $10.00 across [1, 1, 1] -> [3.33, 3.33, 3.34]; $1.00 across [1, 1, 1] -> [0.33, 0.33, 0.34].
    """
    n = len(weights)
    if n == 0:
        return []
    target = q_money(total_amount, "0.01")
    total_w = sum(weights, Decimal("0"))
    if total_w <= Decimal("0"):
        weights = [Decimal("1") for _ in range(n)]
        total_w = Decimal(n)

    shares: list[Decimal] = []
    allocated = Decimal("0.00")
    # The last share with a weight takes the remainder, so a zero-value share never receives a stray cent.
    last_idx = max(i for i in range(n) if weights[i] > Decimal("0"))
    for idx in range(n):
        if idx == last_idx:
            shares.append(q_money(target - allocated, "0.01"))
        else:
            raw_share = (target * weights[idx] / total_w).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
            shares.append(raw_share)
            allocated += raw_share
    return shares


async def recalculate_check(
    db: AsyncSession,
    check: Check,
    eval_time: datetime | None = None,
    apply_offers: bool = True,
) -> Check:
    """
    FR-021..FR-026, FR-055..FR-058, FR-063:
    Server-side recalculation of subtotal, promotions, approved overrides/comps, service charge, and inclusive/exclusive tax.
    """
    if check.status in {"settled", "closed", "split"}:
        raise AppError(409, "CHECK_LOCKED", "Cannot recalculate a settled, split, or closed check (TS-086).")

    if check.parent_id is not None:
        # A split child holds a committed share of its parent; only the payment position can change.
        applied = (
            await db.execute(
                select(func.coalesce(func.sum(Tender.applied), 0)).where(Tender.check_id == check.id, Tender.status == "applied")
            )
        ).scalar_one()
        check.paid_total = q_money(applied, "0.01")
        check.balance_due = max(Decimal("0.00"), q_money(Decimal(str(check.total)) - check.paid_total, "0.01"))
        await db.flush()
        return check

    ts = _as_utc(eval_time) or datetime.now(timezone.utc)
    order = (await db.execute(select(Order).where(Order.id == check.order_id))).scalar_one()

    order_lines = (
        await db.execute(
            select(OrderLine)
            .where(OrderLine.order_id == order.id, OrderLine.line_state != "voided")
            .order_by(OrderLine.created_at.asc(), OrderLine.id.asc())
        )
    ).scalars().all()

    # Sync CheckLines for leaf check if not split child
    existing_cl = (
        await db.execute(
            select(CheckLine).where(CheckLine.check_id == check.id).order_by(CheckLine.created_at.asc())
        )
    ).scalars().all()

    if check.parent_id is None and not existing_cl:
        for ol in order_lines:
            cl = CheckLine(
                tenant_id=check.tenant_id,
                check_id=check.id,
                line_id=ol.id,
                quantity=ol.billable_qty,
                gross=Decimal("0"),
                net=Decimal("0"),
                allocated_discount=Decimal("0"),
            )
            db.add(cl)
            existing_cl.append(cl)
        await db.flush()
    elif check.parent_id is None:
        cl_by_line = {c.line_id: c for c in existing_cl}
        for ol in order_lines:
            if ol.id not in cl_by_line:
                cl = CheckLine(
                    tenant_id=check.tenant_id,
                    check_id=check.id,
                    line_id=ol.id,
                    quantity=ol.billable_qty,
                    gross=Decimal("0"),
                    net=Decimal("0"),
                    allocated_discount=Decimal("0"),
                )
                db.add(cl)
                existing_cl.append(cl)
            else:
                cl_by_line[ol.id].quantity = ol.billable_qty
        # Remove voided lines
        active_ids = {ol.id for ol in order_lines}
        for c in list(existing_cl):
            if c.line_id not in active_ids:
                await db.delete(c)
                existing_cl.remove(c)
        await db.flush()

    ol_map = {ol.id: ol for ol in order_lines}
    variant_ids = {ol.variant_id for ol in order_lines}
    variants = (
        (await db.execute(select(Variant).where(Variant.id.in_(variant_ids)))).scalars().all()
        if variant_ids
        else []
    )
    var_map = {v.id: v for v in variants}
    item_ids = {v.item_id for v in variants}
    items = (
        (await db.execute(select(MenuItem).where(MenuItem.id.in_(item_ids)))).scalars().all()
        if item_ids
        else []
    )
    item_map = {i.id: i for i in items}

    # Approved overrides on lines
    line_ids = [ol.id for ol in order_lines]
    approved_overrides = (
        (
            await db.execute(
                select(Override).where(
                    Override.line_id.in_(line_ids),
                    Override.status == "approved",
                )
            )
        ).scalars().all()
        if line_ids
        else []
    )
    overrides_by_line: dict[uuid.UUID, list[Override]] = {}
    for ov in approved_overrides:
        overrides_by_line.setdefault(ov.line_id, []).append(ov)

    line_gross_list: list[Decimal] = []
    line_override_disc: list[Decimal] = []
    subtotal = Decimal("0.00")
    eligible_drink_units = Decimal("0")

    for cl in existing_cl:
        ol = ol_map.get(cl.line_id)
        if not ol:
            line_gross_list.append(Decimal("0.00"))
            line_override_disc.append(Decimal("0.00"))
            continue
        opt_delta_sum = sum(
            (Decimal(str(o.get("price_delta", 0))) * Decimal(str(o.get("quantity", 1))) for o in (ol.option_snapshot or {}).get("options", [])),
            Decimal("0"),
        )
        effective_unit = Decimal(str(ol.unit_price)) + opt_delta_sum
        gross = q_money(effective_unit * Decimal(str(cl.quantity)), "0.01")
        cl.gross = gross
        subtotal += gross

        ov_disc = Decimal("0.00")
        if ol.is_comp:
            ov_disc = gross
        else:
            for ov in overrides_by_line.get(ol.id, []):
                if ov.override_type == "comp":
                    ov_disc = gross
                else:
                    # Prorate override if check_line has partial quantity
                    ratio = (Decimal(str(cl.quantity)) / Decimal(str(ol.quantity))) if Decimal(str(ol.quantity)) > 0 else Decimal("1")
                    ov_disc += q_money(Decimal(str(ov.amount)) * ratio, "0.01")
        ov_disc = min(gross, ov_disc)
        line_gross_list.append(gross)
        line_override_disc.append(ov_disc)

        var = var_map.get(ol.variant_id)
        itm = item_map.get(var.item_id) if var else None
        cat = (itm.category if itm else "").lower()
        if any(k in cat for k in ("coffee", "drink", "beverage", "tea", "espresso", "latte")) or not cat:
            if gross - ov_disc > Decimal("0"):
                eligible_drink_units += Decimal(str(cl.quantity))

    # Promotional offers in half-open window [starts_at, ends_at) (FR-021, FR-022)
    # Stacking policy: an EXCLUSIVE offer never combines with another one, the rest add up; the guest gets the better result.
    promo_discount = Decimal("0.00")
    applied_offer_codes: list[str] = []
    stackable: list[tuple[str, Decimal]] = []
    exclusive: list[tuple[str, Decimal]] = []
    if apply_offers and check.parent_id is None:
        offers = (
            await db.execute(
                select(Offer)
                .where(Offer.tenant_id == check.tenant_id, Offer.active.is_(True))
                .order_by(Offer.amount.desc())
            )
        ).scalars().all()
        for off in offers:
            sa = _as_utc(off.starts_at)
            ea = _as_utc(off.ends_at)
            # Half-open window [starts_at, ends_at): excluded when ts >= ends_at (AC-022)
            if sa and ts < sa:
                continue
            if ea and ts >= ea:
                continue
            elig = off.eligibility or {}
            req_channels = elig.get("channels")
            if req_channels and order.channel not in req_channels:
                continue
            min_qty = Decimal(str(elig.get("min_qty", 1)))
            req_cats = [c.lower() for c in elig.get("categories", [])]
            qualifying_qty = Decimal("0")
            for idx, cl in enumerate(existing_cl):
                ol = ol_map.get(cl.line_id)
                if not ol or (line_gross_list[idx] - line_override_disc[idx]) <= Decimal("0"):
                    continue
                var = var_map.get(ol.variant_id)
                itm = item_map.get(var.item_id) if var else None
                if not req_cats or (itm and itm.category.lower() in req_cats):
                    qualifying_qty += Decimal(str(cl.quantity))
            if qualifying_qty >= min_qty:
                off_amt = q_money(off.amount, "0.01")
                if elig.get("discount_type") == "percent":
                    rem_base = subtotal - sum(line_override_disc, Decimal("0.00"))
                    off_amt = q_money(rem_base * Decimal(str(off.amount)) / Decimal("100"), "0.01")
                (exclusive if off.stacking_code == "EXCLUSIVE" else stackable).append((off.code, off_amt))
        promo_discount = sum((amt for _, amt in stackable), Decimal("0.00"))
        applied_offer_codes = [code for code, _ in stackable]
        if exclusive:
            best_code, best_amt = max(exclusive, key=lambda o: o[1])
            if best_amt >= promo_discount:
                promo_discount, applied_offer_codes = best_amt, [best_code]

    remaining_after_ov = [max(Decimal("0.00"), g - d) for g, d in zip(line_gross_list, line_override_disc)]
    max_promo = sum(remaining_after_ov, Decimal("0.00"))
    promo_discount = min(promo_discount, max_promo)
    promo_shares = distribute_exact_minor_units(promo_discount, remaining_after_ov)

    total_discount = Decimal("0.00")
    for idx, cl in enumerate(existing_cl):
        line_disc = line_override_disc[idx] + (promo_shares[idx] if idx < len(promo_shares) else Decimal("0.00"))
        cl.allocated_discount = q_money(line_disc, "0.01")
        cl.net = q_money(line_gross_list[idx] - cl.allocated_discount, "0.01")
        total_discount += cl.allocated_discount

    discounted_net = q_money(subtotal - total_discount, "0.01")

    # Outlet published charges (FR-023, FR-024, TS-076)
    charges = (
        await db.execute(
            select(Charge).where(
                Charge.tenant_id == check.tenant_id,
                Charge.outlet_id == check.outlet_id,
                Charge.published.is_(True),
            )
        )
    ).scalars().all()

    service_amt = Decimal("0.00")
    exclusive_tax_amt = Decimal("0.00")
    inclusive_tax_amt = Decimal("0.00")

    for ch in charges:
        if ch.charge_type == "service":
            service_amt += q_money(discounted_net * Decimal(str(ch.rate)), "0.01")

    for ch in charges:
        if ch.charge_type == "tax":
            rate = Decimal(str(ch.rate))
            basis_val = (discounted_net + service_amt) if ch.basis in {"service_inclusive", "net_plus_service"} else discounted_net
            if ch.tax_mode == "inclusive":
                # FR-024 / AC-024: $11.00 inclusive at 10% -> $10.00 net + $1.00 tax
                inc_tax = q_money(basis_val - (basis_val / (Decimal("1") + rate)), "0.01")
                inclusive_tax_amt += inc_tax
            else:
                exclusive_tax_amt += q_money(basis_val * rate, "0.01")

    total_tax = q_money(exclusive_tax_amt + inclusive_tax_amt, "0.01")
    grand_total = q_money(discounted_net + service_amt + exclusive_tax_amt, "0.01")

    # Recompute applied payments
    applied_tenders = (
        await db.execute(
            select(func.coalesce(func.sum(Tender.applied), 0)).where(
                Tender.check_id == check.id,
                Tender.status == "applied",
            )
        )
    ).scalar_one()
    paid_dec = q_money(applied_tenders, "0.01")

    check.subtotal = subtotal
    check.discount = total_discount
    check.service = service_amt
    check.tax = total_tax
    check.total = grand_total
    check.paid_total = paid_dec
    check.balance_due = max(Decimal("0.00"), q_money(grand_total - paid_dec, "0.01"))
    check.pricing_snapshot = {
        "calculated_at": ts.isoformat(),
        "applied_offers": applied_offer_codes,
        "discounted_net": str(discounted_net),
        "inclusive_tax": str(inclusive_tax_amt),
        "exclusive_tax": str(exclusive_tax_amt),
        "service_charge": str(service_amt),
        "apply_offers": apply_offers,
    }
    if paid_dec > Decimal("0") and check.balance_due > Decimal("0"):
        check.status = "partially_paid"
    check.row_version += 1
    await db.flush()
    return check


async def submit_order_to_stations(
    db: AsyncSession,
    order: Order,
    actor_id: uuid.UUID,
    actor_name: str,
    send_key: str | None = None,
) -> dict[str, Any]:
    """
    FR-018, FR-036, FR-043..FR-047, FR-054:
    - Require confirmed payment before firing prepay order.
    - Send only unsent changes (sent_revision < revision).
    - Expand meal-deal combos into separately routed station ticket items.
    - Deduplicate by (station_id, send_key) and queue fallback print job if display offline.
    """
    if order.status == "cancelled":
        raise AppError(409, "INVALID_STATE", "Cancelled order cannot be submitted.")

    outlet = (await db.execute(select(Outlet).where(Outlet.id == order.outlet_id))).scalar_one()

    # FR-043 / AC-043: Prepay orders require settled check before releasing station tickets
    if order.service_policy == "prepay":
        checks = (
            await db.execute(
                select(Check).where(Check.order_id == order.id, Check.parent_id.is_(None))
            )
        ).scalars().all()
        if not checks:
            raise AppError(409, "PREPAY_REQUIRED", "Prepay order requires a calculated and settled check before firing (FR-043).")
        for chk in checks:
            if chk.status not in {"settled", "closed"} or Decimal(str(chk.balance_due)) > Decimal("0"):
                raise AppError(
                    409,
                    "PREPAY_BALANCE_UNSETTLED",
                    f"Prepay order has unsettled balance {chk.balance_due}; payment must be confirmed before release (FR-043 / AC-043).",
                )

    effective_send_key = send_key or f"{order.id}:rev:{order.send_revision + 1}"

    # Check if send_key was already dispatched (FR-047 / TS-022 / TS-066 / NFR-10)
    existing_tickets = (
        await db.execute(
            select(Ticket).where(
                Ticket.tenant_id == order.tenant_id,
                Ticket.order_id == order.id,
                Ticket.send_key == effective_send_key,
            )
        )
    ).scalars().all()
    if existing_tickets:
        return {
            "order_id": str(order.id),
            "send_key": effective_send_key,
            "deduplicated": True,
            "ticket_ids": [str(t.id) for t in existing_tickets],
        }

    unsent_lines = (
        await db.execute(
            select(OrderLine)
            .where(
                OrderLine.order_id == order.id,
                OrderLine.line_state != "voided",
                OrderLine.sent_revision < OrderLine.revision,
            )
            .order_by(OrderLine.created_at.asc())
        )
    ).scalars().all()

    if not unsent_lines:
        all_order_tickets = (
            await db.execute(select(Ticket).where(Ticket.order_id == order.id))
        ).scalars().all()
        return {
            "order_id": str(order.id),
            "send_key": effective_send_key,
            "deduplicated": True,
            "ticket_ids": [str(t.id) for t in all_order_tickets],
        }

    next_rev = order.send_revision + 1
    station_buckets: dict[uuid.UUID, list[dict[str, Any]]] = {}

    for ol in unsent_lines:
        variant = (await db.execute(select(Variant).where(Variant.id == ol.variant_id))).scalar_one()
        menu_item = (await db.execute(select(MenuItem).where(MenuItem.id == variant.item_id))).scalar_one()
        avail = menu_item.availability or {}

        # FR-018 / AC-018: Meal deal combo routing expands components to separate stations
        combo_components = avail.get("combo_components") or []
        if combo_components:
            for idx_c, comp_spec in enumerate(combo_components):
                comp_var_id = uuid.UUID(str(comp_spec["variant_id"]))
                comp_var = (await db.execute(select(Variant).where(Variant.id == comp_var_id))).scalar_one()
                comp_item = (await db.execute(select(MenuItem).where(MenuItem.id == comp_var.item_id))).scalar_one()
                comp_recipe = await resolve_active_recipe(db, order.tenant_id, comp_var.id)
                comp_qty = q_qty(Decimal(str(ol.quantity)) * Decimal(str(comp_spec.get("quantity", 1))))
                station_buckets.setdefault(comp_item.station_id, []).append(
                    {
                        "line": ol,
                        "quantity": comp_qty,
                        "attempt_key": f"{ol.id}:r{ol.revision}:combo{idx_c}",
                        "display": {
                            "label_en": f"{comp_item.label_en} (Combo: {menu_item.label_en})",
                            "label_km": comp_item.label_km,
                            "size_code": comp_var.size_code,
                            "recipe_id": str(comp_recipe.id) if comp_recipe else None,
                            # The guest's options apply to one component, otherwise an extra shot would be issued twice.
                            "options": (ol.option_snapshot or {}).get("options", []) if comp_spec.get("accepts_options", idx_c == 0) else [],
                            "note": ol.note,
                            "dietary_flagged": ol.dietary_flagged,
                            "amended": ol.sent_revision > 0,
                        },
                    }
                )
        else:
            target_station_id = uuid.UUID(str((ol.route_snapshot or {}).get("station_id") or menu_item.station_id))
            station_buckets.setdefault(target_station_id, []).append(
                {
                    "line": ol,
                    "quantity": ol.quantity,
                    "attempt_key": f"{ol.id}:r{ol.revision}",
                    "display": {
                        "label_en": menu_item.label_en,
                        "label_km": menu_item.label_km,
                        "size_code": variant.size_code,
                        "recipe_id": str(ol.recipe_id) if ol.recipe_id else None,
                        "options": (ol.option_snapshot or {}).get("options", []),
                        "note": ol.note,
                        "dietary_flagged": ol.dietary_flagged,
                        "amended": ol.sent_revision > 0,
                    },
                }
            )
        ol.sent_revision = ol.revision
        ol.line_state = "sent"

    created_tickets: list[Ticket] = []
    now = datetime.now(timezone.utc)

    for station_id, bucket in station_buckets.items():
        station = (await db.execute(select(Station).where(Station.id == station_id))).scalar_one()
        t_doc = await next_document_number(db, order.tenant_id, outlet.code, "TKT")
        has_flagged_note = any(bool(entry["display"].get("dietary_flagged")) for entry in bucket)
        fallback_used = not station.display_online

        ticket = Ticket(
            tenant_id=order.tenant_id,
            created_by=actor_id,
            updated_by=actor_id,
            outlet_id=order.outlet_id,
            station_id=station_id,
            order_id=order.id,
            doc_no=t_doc,
            status="queued",
            send_key=effective_send_key,
            send_revision=next_rev,
            sent_at=now,
            requires_note_ack=has_flagged_note,
            fallback_used=fallback_used,
        )
        db.add(ticket)
        await db.flush()

        for entry in bucket:
            ol_ref: OrderLine = entry["line"]
            ti = TicketItem(
                tenant_id=order.tenant_id,
                created_by=actor_id,
                updated_by=actor_id,
                ticket_id=ticket.id,
                line_id=ol_ref.id,
                line_revision=ol_ref.revision,
                quantity=entry["quantity"],
                state_code="queued",
                attempt_key=entry["attempt_key"],
                item_display=entry["display"],
            )
            db.add(ti)

        # FR-046, FR-135: Queue durable device job (or fallback print when display is offline)
        job_type = "fallback_print" if fallback_used else "station_ticket"
        job_op_key = f"job:{station.id}:{effective_send_key}"
        existing_job = (
            await db.execute(
                select(DeviceJob).where(
                    DeviceJob.tenant_id == order.tenant_id,
                    DeviceJob.operation_key == job_op_key,
                )
            )
        ).scalar_one_or_none()
        if existing_job is None:
            db.add(
                DeviceJob(
                    tenant_id=order.tenant_id,
                    created_by=actor_id,
                    outlet_id=order.outlet_id,
                    station_id=station.id,
                    terminal_id=order.terminal_id,
                    source_ref=str(ticket.id),
                    job_type=job_type,
                    operation_key=job_op_key,
                    outcome="queued",
                    attempt_count=1,
                    payload={
                        "ticket_no": ticket.doc_no,
                        "station": station.name,
                        "fallback_printer": station.fallback_printer,
                        "pickup_no": order.pickup_no,
                    },
                )
            )
        created_tickets.append(ticket)

    order.send_revision = next_rev
    order.order_version += 1
    if order.status in {"open", "fulfilled"}:
        # A further round on an open table bill puts the order back into production.
        order.status = "submitted"
    order.row_version += 1

    # Ensure takeaway / pickup queue entry exists without guest PII (FR-115)
    if order.pickup_no:
        pq = (
            await db.execute(
                select(PickupQueue).where(
                    PickupQueue.tenant_id == order.tenant_id,
                    PickupQueue.order_id == order.id,
                )
            )
        ).scalar_one_or_none()
        if pq is None:
            db.add(
                PickupQueue(
                    tenant_id=order.tenant_id,
                    created_by=actor_id,
                    outlet_id=order.outlet_id,
                    order_id=order.id,
                    public_code=order.pickup_no,
                    state="preparing",
                )
            )
        elif pq.state != "preparing":
            pq.state, pq.ready_at, pq.collected_at = "preparing", None, None

    await record_audit_event(
        db,
        order.tenant_id,
        actor_name,
        "ORDER_SUBMITTED",
        str(order.id),
        {"send_key": effective_send_key, "send_revision": next_rev, "tickets": [t.doc_no for t in created_tickets]},
        outlet_id=order.outlet_id,
        created_by=actor_id,
    )
    await db.flush()
    return {
        "order_id": str(order.id),
        "send_key": effective_send_key,
        "deduplicated": False,
        "ticket_ids": [str(t.id) for t in created_tickets],
    }


async def start_ticket_item_and_issue_recipe(
    db: AsyncSession,
    ticket_item: TicketItem,
    actor_id: uuid.UUID,
    actor_name: str,
) -> dict[str, Any]:
    """
    FR-015, FR-016, FR-049, FR-075, FR-079, FR-083, FR-084, TS-023, TS-036, TS-067..TS-069, TS-080, TS-083:
    - Idempotent single preparation start & single ingredient issue per ticket_item attempt_key.
    - Applies frozen recipe + option substitutions ('replace') and additions ('add').
    - Allocates FEFO eligible lots in the outlet (excluding quarantined & expired lots).
    - Rolls back if any ingredient has insufficient eligible stock.
    """
    # Two devices pressing start at once are serialised on the item row, so the second one sees the first one's issue.
    await db.execute(
        select(TicketItem).where(TicketItem.id == ticket_item.id).with_for_update().execution_options(populate_existing=True)
    )
    ticket = (await db.execute(select(Ticket).where(Ticket.id == ticket_item.ticket_id))).scalar_one()
    if ticket.requires_note_ack and ticket.acknowledged_at is None:
        raise AppError(
            409,
            "DIETARY_ACK_REQUIRED",
            "Ticket contains a flagged dietary preparation note requiring station acknowledgment before start (FR-044 / AC-044).",
        )

    # Idempotent replay guard (FR-049 / NFR-12 / TS-023 / TS-069)
    prior_usage = (
        await db.execute(
            select(UsageEvent).where(
                UsageEvent.tenant_id == ticket_item.tenant_id,
                UsageEvent.ticket_item_id == ticket_item.id,
            )
        )
    ).scalars().all()
    if ticket_item.state_code in {"preparing", "ready"} or prior_usage:
        return {
            "ticket_item_id": str(ticket_item.id),
            "already_started": True,
            "issues": [
                {"ingredient_id": str(u.ingredient_id), "lot_id": str(u.lot_id), "quantity": float(u.quantity)}
                for u in prior_usage
            ],
        }
    if ticket_item.state_code in {"cancelled", "disposed"}:
        raise AppError(409, "INVALID_STATE", "Cancelled or disposed ticket item cannot start preparation.")

    ol = (await db.execute(select(OrderLine).where(OrderLine.id == ticket_item.line_id))).scalar_one()
    order = (await db.execute(select(Order).where(Order.id == ol.order_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == ticket.outlet_id))).scalar_one()
    # Stock leaves on the day it is prepared; an order opened yesterday must not use a lot that expired today.
    today_bdate = max(order.business_date, compute_trading_date(zone_name=outlet.zone, cutoff_hhmm=outlet.trading_cutoff))

    display_meta = ticket_item.item_display or {}
    recipe_id_str = display_meta.get("recipe_id") or (str(ol.recipe_id) if ol.recipe_id else None)
    recipe: Recipe | None = None
    if recipe_id_str:
        recipe = (await db.execute(select(Recipe).where(Recipe.id == uuid.UUID(recipe_id_str)))).scalar_one_or_none()
    if recipe is None:
        recipe = await resolve_active_recipe(db, ticket_item.tenant_id, ol.variant_id)

    # Build base ingredient requirements in base units
    # Map: ingredient_id -> {"qty": Decimal, "component_id": UUID | None}
    req_by_ing: dict[uuid.UUID, dict[str, Any]] = {}
    servings_div = Decimal(str(recipe.servings)) if (recipe and Decimal(str(recipe.servings)) > 0) else Decimal("1")
    item_qty = Decimal(str(ticket_item.quantity))

    if recipe is not None:
        comps = (
            await db.execute(
                select(Component)
                .where(Component.recipe_id == recipe.id)
                .order_by(Component.created_at.asc())
            )
        ).scalars().all()
        for comp in comps:
            ing = (await db.execute(select(Ingredient).where(Ingredient.id == comp.ingredient_id))).scalar_one()
            base_per_recipe = convert_to_base_unit(comp.quantity, comp.unit_code, ing.base_unit)
            loss_mult = Decimal("1") + Decimal(str(comp.loss_factor or 0))
            needed = q_qty((base_per_recipe / servings_div) * item_qty * loss_mult)
            prev = req_by_ing.get(ing.id, {"qty": Decimal("0"), "component_id": comp.id})
            req_by_ing[ing.id] = {"qty": prev["qty"] + needed, "component_id": comp.id}

    # Apply option ingredient deltas: substitutions ('replace') first, additions ('add') second (Section 10.4)
    options_snap = display_meta["options"] if "options" in display_meta else (ol.option_snapshot or {}).get("options", [])

    async def _find_ing(ref_id: str | None, ref_sku: str | None) -> Ingredient | None:
        if ref_id:
            try:
                return (
                    await db.execute(select(Ingredient).where(Ingredient.id == uuid.UUID(str(ref_id))))
                ).scalar_one_or_none()
            except Exception:
                pass
        if ref_sku:
            return (
                await db.execute(
                    select(Ingredient).where(
                        Ingredient.tenant_id == ticket_item.tenant_id,
                        Ingredient.sku == str(ref_sku),
                    )
                )
            ).scalar_one_or_none()
        return None

    all_deltas: list[dict[str, Any]] = []
    for opt_entry in options_snap:
        opt_qty_mult = Decimal(str(opt_entry.get("quantity", 1)))
        raw_delta = opt_entry.get("ingredient_delta") or {}
        delta_items = raw_delta.get("changes", [raw_delta]) if isinstance(raw_delta, dict) else raw_delta
        for d in delta_items:
            if isinstance(d, dict) and d.get("mode"):
                d_copy = dict(d)
                d_copy["_opt_mult"] = opt_qty_mult
                all_deltas.append(d_copy)

    # 1) Substitutions ('replace') — FR-016 / AC-016 / TS-067 (e.g., remove dairy, add oat)
    for d in [x for x in all_deltas if x.get("mode") == "replace"]:
        target_ing = await _find_ing(d.get("replaces_ingredient_id"), d.get("replaces_sku"))
        if target_ing and target_ing.id in req_by_ing:
            del req_by_ing[target_ing.id]
        new_ing = await _find_ing(d.get("ingredient_id"), d.get("ingredient_sku"))
        if new_ing:
            conv = convert_to_base_unit(d.get("quantity", 0), d.get("unit_code", new_ing.base_unit), new_ing.base_unit)
            needed = q_qty(conv * item_qty * d["_opt_mult"])
            prev = req_by_ing.get(new_ing.id, {"qty": Decimal("0"), "component_id": None})
            req_by_ing[new_ing.id] = {"qty": prev["qty"] + needed, "component_id": prev["component_id"]}

    # 2) Additions ('add') — FR-015 / AC-015 / TS-036 (e.g., +9g espresso beans per extra shot)
    for d in [x for x in all_deltas if x.get("mode") == "add"]:
        add_ing = await _find_ing(d.get("ingredient_id"), d.get("ingredient_sku"))
        if add_ing:
            conv = convert_to_base_unit(d.get("quantity", 0), d.get("unit_code", add_ing.base_unit), add_ing.base_unit)
            needed = q_qty(conv * item_qty * d["_opt_mult"])
            prev = req_by_ing.get(add_ing.id, {"qty": Decimal("0"), "component_id": None})
            req_by_ing[add_ing.id] = {"qty": prev["qty"] + needed, "component_id": prev["component_id"]}

    # Lock & allocate FEFO lots in stable ingredient order (FR-083, FR-084, TS-038, TS-080)
    outlet_locs = (
        await db.execute(
            select(Location).where(
                Location.outlet_id == ticket.outlet_id,
                Location.location_type.in_(["prep", "store"]),
                Location.active.is_(True),
            )
        )
    ).scalars().all()
    loc_ids = [loc.id for loc in outlet_locs]
    prep_loc_ids = {loc.id for loc in outlet_locs if loc.location_type == "prep"}

    planned_allocations: list[tuple[Ingredient, Lot, Decimal, uuid.UUID | None]] = []

    for ing_id in sorted(req_by_ing.keys(), key=str):
        req_qty = req_by_ing[ing_id]["qty"]
        comp_id = req_by_ing[ing_id]["component_id"]
        if req_qty <= Decimal("0"):
            continue
        ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id))).scalar_one()
        lots = (
            await db.execute(
                select(Lot)
                .where(
                    Lot.tenant_id == ticket_item.tenant_id,
                    Lot.ingredient_id == ing_id,
                    Lot.location_id.in_(loc_ids) if loc_ids else False,
                    Lot.state_code == "eligible",
                    Lot.current_qty > 0,
                )
                .with_for_update()
            )
        ).scalars().all() if loc_ids else []

        # Leave out expired and not yet released lots (FR-084); sort FEFO: earliest expiry (None last), received_at, lot_code, id (FR-083)
        now_ts = datetime.now(timezone.utc)
        eligible_lots = [
            l
            for l in lots
            if (l.expiry is None or l.expiry >= today_bdate) and (l.eligible_from is None or _as_utc(l.eligible_from) <= now_ts)
        ]
        eligible_lots.sort(
            key=lambda l: (
                0 if l.location_id in prep_loc_ids else 1,
                0 if l.expiry is not None else 1,
                l.expiry or date(9999, 12, 31),
                _as_utc(l.received_at) or datetime.min.replace(tzinfo=timezone.utc),
                l.lot_code,
                str(l.id),
            )
        )

        rem = req_qty
        for lot in eligible_lots:
            if rem <= Decimal("0"):
                break
            avail_qty = Decimal(str(lot.current_qty))
            take = min(avail_qty, rem)
            if take > Decimal("0"):
                planned_allocations.append((ing, lot, q_qty(take), comp_id))
                rem = q_qty(rem - take)

        if rem > Decimal("0"):
            raise AppError(
                409,
                "INGREDIENT_SHORTAGE",
                f"Insufficient eligible stock for '{ing.name}': short by {rem} {ing.base_unit} (TS-080).",
                details={"ingredient_id": str(ing.id), "sku": ing.sku, "shortage": float(rem), "unit": ing.base_unit},
            )

    now = datetime.now(timezone.utc)
    issues_out: list[dict[str, Any]] = []
    total_cogs = Decimal("0.0000")

    for idx_a, (ing, lot, take_qty, comp_id) in enumerate(planned_allocations):
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) - take_qty)
        lot.row_version += 1
        mov = Movement(
            tenant_id=ticket_item.tenant_id,
            outlet_id=ticket.outlet_id,
            created_by=actor_id,
            lot_id=lot.id,
            signed_qty=-take_qty,
            source_ref=str(ticket_item.id),
            event_type="usage",
            occurred_at=now,
        )
        db.add(mov)
        await db.flush()

        ev_key = f"usage:{ticket_item.attempt_key}:{ing.id}:{lot.id}:{idx_a}"
        ue = UsageEvent(
            tenant_id=ticket_item.tenant_id,
            outlet_id=ticket.outlet_id,
            created_by=actor_id,
            ticket_item_id=ticket_item.id,
            ingredient_id=ing.id,
            lot_id=lot.id,
            quantity=take_qty,
            unit_cost=lot.unit_cost,
            event_key=ev_key,
            component_id=comp_id,
            movement_id=mov.id,
        )
        db.add(ue)
        line_cost = Decimal(str(take_qty)) * Decimal(str(lot.unit_cost))
        total_cogs += line_cost
        issues_out.append(
            {
                "ingredient_id": str(ing.id),
                "ingredient_sku": ing.sku,
                "ingredient_name": ing.name,
                "lot_id": str(lot.id),
                "lot_code": lot.lot_code,
                "quantity": float(take_qty),
                "unit": ing.base_unit,
                "unit_cost": float(lot.unit_cost),
                "cost": float(q_money(line_cost, "0.0001")),
            }
        )

    ticket_item.state_code = "preparing"
    ticket_item.started_at = now
    ticket_item.row_version += 1

    if ticket.started_at is None:
        ticket.started_at = now
    if ticket.acknowledged_at is None:
        ticket.acknowledged_at = now
    if ticket.status in {"queued", "acknowledged"}:
        ticket.status = "preparing"
    ticket.row_version += 1

    # Post balanced COGS journal (EX-03: DR 501 F&B cost / CR 130 Inventory)
    rounded_cogs = q_money(total_cogs, "0.0001")
    if rounded_cogs > Decimal("0"):
        await post_balanced_journal(
            db=db,
            tenant_id=ticket_item.tenant_id,
            outlet_id=ticket.outlet_id,
            event_ref=f"COGS:{ticket_item.attempt_key}",
            currency=outlet.base_currency,
            posting_date=today_bdate,
            lines=[
                {"account_code": "501", "debit": rounded_cogs, "credit": Decimal("0"), "description": f"Recipe issue {ticket.doc_no}"},
                {"account_code": "130", "debit": Decimal("0"), "credit": rounded_cogs, "description": f"Inventory deduction {ticket.doc_no}"},
            ],
            created_by=actor_id,
        )

    await db.flush()
    return {
        "ticket_item_id": str(ticket_item.id),
        "already_started": False,
        "total_cogs": float(rounded_cogs),
        "issues": issues_out,
    }


async def finalize_settled_check(
    db: AsyncSession,
    check: Check,
    actor_id: uuid.UUID,
    actor_name: str,
    locale: str = "en",
) -> Receipt:
    """
    FR-061, FR-064, FR-107..FR-109, FR-127:
    - Generates single numbered final receipt per settled check.
    - Awards eligible loyalty points once per check (excluding service/tax when configured).
    - Posts balanced sales journal (101 Cash / 102 QR clearing -> 400 Menu sales / 205 Tax & service).
    - Resolves parent split check & releases table session when all sibling checks are settled.
    """
    outlet = (await db.execute(select(Outlet).where(Outlet.id == check.outlet_id))).scalar_one()
    order = (await db.execute(select(Order).where(Order.id == check.order_id))).scalar_one()

    existing_rcp = (
        await db.execute(
            select(Receipt).where(
                Receipt.tenant_id == check.tenant_id,
                Receipt.check_id == check.id,
                Receipt.is_final.is_(True),
            )
        )
    ).scalar_one_or_none()

    if existing_rcp is None:
        rcp_no = await next_document_number(
            db,
            check.tenant_id,
            outlet.code,
            "RCP",
            period_key=str(order.business_date.year),
            custom_format="receipt",
        )
        tenders = (
            await db.execute(
                select(Tender).where(
                    Tender.check_id == check.id,
                    Tender.status == "applied",
                )
            )
        ).scalars().all()
        snapshot = {
            "outlet_code": outlet.code,
            "outlet_name": outlet.name,
            "outlet_name_km": outlet.name_km,
            "business_date": order.business_date.isoformat(),
            "order_no": order.doc_no,
            "pickup_no": order.pickup_no,
            "channel": order.channel,
            "currency": check.currency,
            "subtotal": str(q_money(check.subtotal)),
            "discount": str(q_money(check.discount)),
            "service": str(q_money(check.service)),
            "tax": str(q_money(check.tax)),
            "total": str(q_money(check.total)),
            "tenders": [
                {
                    "method": t.method,
                    "currency": t.currency,
                    "received": str(q_money(t.received)),
                    "applied": str(q_money(t.applied)),
                    "change": str(q_money(t.change_amount)),
                    "fx_rate": str(t.fx_rate_snapshot),
                    "provider_ref": t.provider_ref,
                }
                for t in tenders
            ],
            **await _receipt_lines(db, check),
        }
        existing_rcp = Receipt(
            tenant_id=check.tenant_id,
            outlet_id=outlet.id,
            created_by=actor_id,
            updated_by=actor_id,
            check_id=check.id,
            receipt_no=rcp_no,
            snapshot=snapshot,
            locale=locale,
            is_final=True,
            template_version=1,
        )
        db.add(existing_rcp)
        await db.flush()

        # Queue durable receipt print job (FR-135)
        job_key = f"rcp-print:{existing_rcp.receipt_no}"
        prev_job = (
            await db.execute(
                select(DeviceJob).where(
                    DeviceJob.tenant_id == check.tenant_id,
                    DeviceJob.operation_key == job_key,
                )
            )
        ).scalar_one_or_none()
        if prev_job is None:
            db.add(
                DeviceJob(
                    tenant_id=check.tenant_id,
                    created_by=actor_id,
                    outlet_id=outlet.id,
                    terminal_id=order.terminal_id,
                    source_ref=str(existing_rcp.id),
                    job_type="receipt_print",
                    operation_key=job_key,
                    outcome="queued",
                    attempt_count=1,
                    payload={"receipt_no": existing_rcp.receipt_no, "check_id": str(check.id)},
                )
            )

    if order.customer_id is not None:
        await award_check_points(db, check, order.customer_id, actor_id)

    # Balanced double-entry accounting journal (FR-127, EX-02)
    tenders_all = (
        await db.execute(
            select(Tender).where(
                Tender.check_id == check.id,
                Tender.status == "applied",
            )
        )
    ).scalars().all()
    cash_dr = sum((Decimal(str(t.applied)) for t in tenders_all if t.method == "cash"), Decimal("0"))
    noncash_dr = sum((Decimal(str(t.applied)) for t in tenders_all if t.method != "cash"), Decimal("0"))
    total_dr = q_money(cash_dr + noncash_dr, "0.0001")
    if total_dr > Decimal("0"):
        excl_tax = Decimal(str((check.pricing_snapshot or {}).get("exclusive_tax", "0")))
        inc_tax = Decimal(str((check.pricing_snapshot or {}).get("inclusive_tax", "0")))
        svc = Decimal(str(check.service))
        liabilities_cr = q_money(svc + excl_tax + inc_tax, "0.0001")
        sales_cr = q_money(total_dr - liabilities_cr, "0.0001")
        j_lines: list[dict[str, Any]] = []
        if cash_dr > Decimal("0"):
            j_lines.append({"account_code": "101", "debit": cash_dr, "credit": Decimal("0"), "description": f"Cash receipt {existing_rcp.receipt_no}"})
        if noncash_dr > Decimal("0"):
            j_lines.append({"account_code": "102", "debit": noncash_dr, "credit": Decimal("0"), "description": f"QR/electronic clearing {existing_rcp.receipt_no}"})
        if sales_cr > Decimal("0"):
            j_lines.append({"account_code": "400", "debit": Decimal("0"), "credit": sales_cr, "description": f"Menu sales {existing_rcp.receipt_no}"})
        if liabilities_cr > Decimal("0"):
            j_lines.append({"account_code": "205", "debit": Decimal("0"), "credit": liabilities_cr, "description": f"Tax & service {existing_rcp.receipt_no}"})
        await post_balanced_journal(
            db=db,
            tenant_id=check.tenant_id,
            outlet_id=outlet.id,
            event_ref=f"SALE:{check.doc_no}",
            currency=check.currency,
            posting_date=order.business_date,
            lines=j_lines,
            created_by=actor_id,
        )

    # FR-064 / AC-064: Close split parent check & table session once all child balances are settled
    if check.parent_id is not None:
        siblings = (
            await db.execute(select(Check).where(Check.parent_id == check.parent_id))
        ).scalars().all()
        if siblings and all(s.status in {"settled", "closed"} for s in siblings):
            parent_chk = (await db.execute(select(Check).where(Check.id == check.parent_id))).scalar_one_or_none()
            if parent_chk and parent_chk.status == "split":
                parent_chk.status = "closed"
                parent_chk.balance_due = Decimal("0.00")
                parent_chk.row_version += 1

    await db.flush()
    await release_session_if_paid(db, order, close_now=check.parent_id is not None)
    await close_order_if_complete(db, order)
    await db.flush()
    return existing_rcp


async def award_check_points(db: AsyncSession, check: Check, customer_id: uuid.UUID, actor_id: uuid.UUID | None) -> PointEvent | None:
    """FR-107..FR-109: points of a paid bill by the program version in force, once per bill."""
    key = f"loyalty:award:{check.id}"
    known = (await db.execute(select(PointEvent).where(PointEvent.tenant_id == check.tenant_id, PointEvent.event_key == key))).scalar_one_or_none()
    if known is not None:
        return known
    rule = await active_loyalty_rule(db, check.tenant_id)
    if rule is None:
        return None
    # FR-108: service charge and tax earn nothing when the program counts net food value.
    inclusive_tax = Decimal(str((check.pricing_snapshot or {}).get("inclusive_tax", "0")))
    net_food = Decimal(str(check.subtotal)) - Decimal(str(check.discount)) - inclusive_tax
    spend = max(Decimal("0"), net_food) if rule.exclude_service_and_tax else Decimal(str(check.total))
    if spend < Decimal(str(rule.minimum_spend)):
        return None
    rounding = ROUND_FLOOR if rule.rounding_mode == "floor" else ROUND_HALF_UP
    points = int((spend * Decimal(str(rule.points_per_unit))).to_integral_value(rounding=rounding))
    customer = await current_customer(db, customer_id)
    if points <= 0 or customer is None:
        return None
    customer.points_balance += points
    event = PointEvent(
        tenant_id=check.tenant_id,
        created_by=actor_id,
        customer_id=customer.id,
        check_id=check.id,
        points=points,
        event_type="award",
        event_key=key,
        rule_id=rule.id,
    )
    db.add(event)
    return event


async def active_loyalty_rule(db: AsyncSession, tenant_id: uuid.UUID) -> LoyaltyRule | None:
    return (
        await db.execute(
            select(LoyaltyRule)
            .where(LoyaltyRule.tenant_id == tenant_id, LoyaltyRule.published.is_(True), LoyaltyRule.effective_at <= datetime.now(timezone.utc))
            .order_by(LoyaltyRule.version.desc())
        )
    ).scalars().first()


async def current_customer(db: AsyncSession, customer_id: uuid.UUID) -> Customer | None:
    """The profile that is in use now, following a merge."""
    customer = (await db.execute(select(Customer).where(Customer.id == customer_id).with_for_update())).scalar_one_or_none()
    while customer is not None and customer.merged_to is not None:
        customer = (await db.execute(select(Customer).where(Customer.id == customer.merged_to).with_for_update())).scalar_one_or_none()
    return customer


async def _receipt_lines(db: AsyncSession, check: Check) -> dict[str, Any]:
    """Item lines frozen on the receipt. A share of an equal or amount split shows the shared bill it belongs to."""
    source_id = check.id
    rows = (await db.execute(select(CheckLine).where(CheckLine.check_id == check.id).order_by(CheckLine.created_at.asc()))).scalars().all()
    shared: dict[str, Any] = {}
    if not rows and check.parent_id is not None:
        source_id = check.parent_id
        parent = (await db.execute(select(Check).where(Check.id == source_id))).scalar_one()
        shared = {"share_of": parent.doc_no, "share_of_total": str(q_money(parent.total))}
        rows = (await db.execute(select(CheckLine).where(CheckLine.check_id == source_id).order_by(CheckLine.created_at.asc()))).scalars().all()
    lines: list[dict[str, Any]] = []
    for cl in rows:
        ol = (await db.execute(select(OrderLine).where(OrderLine.id == cl.line_id))).scalar_one()
        variant = (await db.execute(select(Variant).where(Variant.id == ol.variant_id))).scalar_one()
        item = (await db.execute(select(MenuItem).where(MenuItem.id == variant.item_id))).scalar_one()
        lines.append(
            {
                "label_en": item.label_en,
                "label_km": item.label_km,
                "size_code": variant.size_code,
                "quantity": format(Decimal(str(cl.quantity)).normalize(), "f"),
                "options": [o.get("label_en") for o in (ol.option_snapshot or {}).get("options", [])],
                "gross": str(q_money(cl.gross)),
                "discount": str(q_money(cl.allocated_discount)),
                "net": str(q_money(cl.net)),
                "complimentary": bool(ol.is_comp),
            }
        )
    return {"lines": lines, **shared}


async def order_is_paid(db: AsyncSession, order: Order) -> bool:
    roots = (await db.execute(select(Check).where(Check.order_id == order.id, Check.parent_id.is_(None)))).scalars().all()
    return bool(roots) and all(c.status in {"settled", "closed"} for c in roots)


async def release_session_if_paid(db: AsyncSession, order: Order, close_now: bool = False) -> None:
    """FR-064: the table is free only when every order of the session that has items is paid."""
    if not order.session_id:
        return
    sess = (await db.execute(select(TableSession).where(TableSession.id == order.session_id))).scalar_one_or_none()
    if not sess or sess.status != "open":
        return
    orders = (await db.execute(select(Order).where(Order.session_id == sess.id, Order.status != "cancelled"))).scalars().all()
    for o in orders:
        if await order_is_paid(db, o):
            continue
        has_items = (
            await db.execute(select(OrderLine.id).where(OrderLine.order_id == o.id, OrderLine.line_state != "voided").limit(1))
        ).first()
        if has_items:
            return
    sess.status = "closed" if close_now else "settled"
    if close_now:
        sess.closed_at = datetime.now(timezone.utc)
    sess.row_version += 1


async def close_order_if_complete(db: AsyncSession, order: Order) -> None:
    """fulfilled -> closed once the food is handed over and the bill is paid."""
    if order.status == "fulfilled" and await order_is_paid(db, order):
        order.status = "closed"
        order.row_version += 1
