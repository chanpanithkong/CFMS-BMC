"""
M14 partner orders: checking what a delivery partner sent against our own menu and turning it into one internal order.

FR-114: an order with an unknown code, an unavailable item, a missing choice or a different total waits for a person.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.flr_ord_kds import LineOption, Order, OrderLine, Station
from app.models.iam_mnu_prc import MenuItem, ModifierGroup, Option, Outlet, Terminal, Variant
from app.services.common import compute_trading_date, next_document_number, q_money, q_qty
from app.services.pos_engine import (
    resolve_active_recipe,
    resolve_effective_variant_price,
    validate_and_resolve_options,
    validate_item_channel_availability,
)

CHANNEL = "delivery"


@dataclass
class PartnerLine:
    item: MenuItem
    variant: Variant
    quantity: Decimal
    unit_price: Decimal
    options: list[Option]
    note: str | None

    @property
    def total(self) -> Decimal:
        extras = sum((Decimal(str(o.price_delta)) for o in self.options), Decimal("0"))
        return q_money((self.unit_price + extras) * self.quantity)


@dataclass
class MappedOrder:
    lines: list[PartnerLine] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((x.total for x in self.lines), Decimal("0.00"))


async def _find_size(db: AsyncSession, tenant_id: uuid.UUID, row: dict[str, Any]) -> tuple[MenuItem, Variant]:
    if row.get("variant_id"):
        variant = (await db.execute(select(Variant).where(Variant.id == uuid.UUID(str(row["variant_id"]))))).scalar_one_or_none()
        if variant is None:
            raise AppError(422, "UNMAPPED_ITEM", f"Unknown menu size {row['variant_id']}.")
        return (await db.execute(select(MenuItem).where(MenuItem.id == variant.item_id))).scalar_one(), variant
    sku = str(row.get("sku") or "").strip()
    item = (await db.execute(select(MenuItem).where(MenuItem.tenant_id == tenant_id, MenuItem.sku == sku))).scalar_one_or_none()
    if item is None:
        raise AppError(422, "UNMAPPED_ITEM", f"Unknown menu code '{sku}'.")
    sizes = (await db.execute(select(Variant).where(Variant.item_id == item.id))).scalars().all()
    if row.get("size_code"):
        sizes = [v for v in sizes if v.size_code.lower() == str(row["size_code"]).lower()]
    if len(sizes) != 1:
        raise AppError(422, "UNMAPPED_ITEM", f"The size of '{sku}' is not clear.")
    return item, sizes[0]


async def _find_options(db: AsyncSession, item: MenuItem, codes: list[Any]) -> list[uuid.UUID]:
    """Partner option codes looked up within the item, because two items may use the same code."""
    ids = []
    for raw in codes:
        code = str(raw.get("option_code") if isinstance(raw, dict) else raw)
        option = (
            await db.execute(
                select(Option).join(ModifierGroup, ModifierGroup.id == Option.group_id).where(ModifierGroup.item_id == item.id, Option.option_code == code)
            )
        ).scalars().first()
        if option is None:
            raise AppError(422, "UNMAPPED_OPTION", f"Unknown option '{code}' for {item.sku}.")
        ids.append(option.id)
    return ids


async def map_partner_order(db: AsyncSession, outlet: Outlet, items: Any, stated_total: Any) -> MappedOrder:
    result = MappedOrder()
    now = datetime.now(timezone.utc)
    if not isinstance(items, list) or not items:
        result.issues.append("The order has no items.")
        return result
    for row in items:
        try:
            if not isinstance(row, dict):
                raise AppError(422, "UNMAPPED_ITEM", "An order line cannot be read.")
            item, variant = await _find_size(db, outlet.tenant_id, row)
            await validate_item_channel_availability(db, item, variant, outlet, CHANNEL, now)
            quantity = q_qty(row.get("quantity", 1))
            if quantity <= 0:
                raise AppError(422, "INVALID_QUANTITY", f"The quantity of {item.sku} must be more than zero.")
            options, _ = await validate_and_resolve_options(db, outlet.tenant_id, item.id, await _find_options(db, item, row.get("options") or []))
            price = await resolve_effective_variant_price(db, outlet.tenant_id, outlet.id, CHANNEL, outlet.base_currency, variant, now)
            result.lines.append(PartnerLine(item, variant, quantity, Decimal(str(price)), options, str(row["note"]) if row.get("note") else None))
        except AppError as exc:
            result.issues.append(exc.message)
        except (ValueError, ArithmeticError):
            result.issues.append("An order line has a value that cannot be read.")
    if stated_total is not None and not result.issues and q_money(stated_total) != q_money(result.total):
        result.issues.append(f"The partner total {q_money(stated_total)} differs from our total {q_money(result.total)}.")
    return result


async def create_internal_order(db: AsyncSession, outlet: Outlet, actor_id: uuid.UUID, external_ref: str, mapped: MappedOrder) -> Order:
    terminal = (await db.execute(select(Terminal).where(Terminal.outlet_id == outlet.id, Terminal.enabled.is_(True)))).scalars().first()
    if terminal is None:
        raise AppError(409, "TERMINAL_REQUIRED", "The outlet needs an active terminal to receive partner orders.")
    now = datetime.now(timezone.utc)
    trading_date = compute_trading_date(now, outlet.zone, outlet.trading_cutoff)
    order = Order(
        tenant_id=outlet.tenant_id,
        created_by=actor_id,
        outlet_id=outlet.id,
        doc_no=await next_document_number(db, outlet.tenant_id, outlet.code, "ORD", period_key=str(trading_date.year)),
        status="open",
        terminal_id=terminal.id,
        channel=CHANNEL,
        pickup_no=f"D-{external_ref}"[:32],
        business_date=trading_date,
        order_version=1,
        service_policy="postpay",
        send_revision=0,
    )
    db.add(order)
    await db.flush()
    for x in mapped.lines:
        recipe = await resolve_active_recipe(db, outlet.tenant_id, x.variant.id, now)
        station = (await db.execute(select(Station).where(Station.id == x.item.station_id))).scalar_one()
        line = OrderLine(
            tenant_id=outlet.tenant_id,
            created_by=actor_id,
            order_id=order.id,
            variant_id=x.variant.id,
            quantity=x.quantity,
            billable_qty=x.quantity,
            unit_price=x.unit_price,
            recipe_id=recipe.id if recipe else None,
            note=x.note,
            option_snapshot={
                "options": [
                    {
                        "option_id": str(o.id), "option_code": o.option_code, "label_en": o.label_en, "label_km": o.label_km,
                        "price_delta": float(o.price_delta), "quantity": 1, "ingredient_delta": o.ingredient_delta or {},
                    }
                    for o in x.options
                ]
            },
            route_snapshot={"station_id": str(station.id), "station_code": station.code, "station_name": station.name},
            line_state="draft",
        )
        db.add(line)
        await db.flush()
        for o in x.options:
            db.add(
                LineOption(
                    tenant_id=outlet.tenant_id, created_by=actor_id, line_id=line.id, option_id=o.id,
                    quantity=Decimal("1"), price_delta=o.price_delta, preparation_text=o.label_en,
                )
            )
    await db.flush()
    return order
