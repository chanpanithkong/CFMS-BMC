"""
M16 staged imports (FR-133, FR-134): check every row of a batch first, then write it with stable keys.

menu       sku, label_en, label_km, category, size_code, price, currency, station_code
recipes    variant_sku, size_code, name, components: [{ingredient_sku, quantity, unit_code}]
inventory  sku, name, base_unit, reorder_level, purchase_pack and, for opening stock, opening_qty, location_code, lot_code, unit_cost, expiry
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.flr_ord_kds import Station
from app.models.iam_mnu_prc import MenuItem, Outlet, Variant
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Component, Ingredient, Location, Lot, Movement, Recipe
from app.services.common import compute_trading_date, convert_to_base_unit, post_balanced_journal, q_money, q_qty

BATCH_TYPES = ("menu", "recipes", "inventory")
BASE_UNITS = {"g", "ml", "pcs"}
DEFAULT_SIZE = "STD"


def _key(value: Any) -> str:
    return str(value or "").strip().upper()


def _number(row: dict[str, Any], name: str, errors: list[str], default: Any = None, above_zero: bool = False) -> Decimal | None:
    raw = row.get(name, default)
    if raw is None or raw == "":
        return None
    try:
        value = Decimal(str(raw))
    except ArithmeticError:
        value = Decimal("NaN")
    if not value.is_finite() or value < 0 or (above_zero and value == 0):
        errors.append(f"{name} must be a number {'above' if above_zero else 'of at least'} zero")
        return None
    return value


class ImportReader:
    """Looks up the records a batch refers to."""

    def __init__(self, db: AsyncSession, tenant_id: uuid.UUID):
        self.db, self.tenant_id = db, tenant_id

    async def ingredient(self, sku: Any) -> Ingredient | None:
        return (await self.db.execute(select(Ingredient).where(Ingredient.tenant_id == self.tenant_id, Ingredient.sku == _key(sku)))).scalar_one_or_none()

    async def item(self, sku: Any) -> MenuItem | None:
        return (await self.db.execute(select(MenuItem).where(MenuItem.tenant_id == self.tenant_id, MenuItem.sku == _key(sku)))).scalar_one_or_none()

    async def size(self, sku: Any, size_code: Any) -> Variant | None:
        item = await self.item(sku)
        if item is None:
            return None
        sizes = (await self.db.execute(select(Variant).where(Variant.item_id == item.id))).scalars().all()
        if size_code:
            sizes = [v for v in sizes if _key(v.size_code) == _key(size_code)]
        return sizes[0] if len(sizes) == 1 else None

    async def station(self, code: Any) -> Station | None:
        stmt = select(Station).where(Station.tenant_id == self.tenant_id).order_by(Station.code.asc())
        if code:
            stmt = stmt.where(Station.code == str(code).strip())
        return (await self.db.execute(stmt)).scalars().first()

    async def location(self, code: Any) -> Location | None:
        return (await self.db.execute(select(Location).where(Location.tenant_id == self.tenant_id, Location.location_code == str(code or "").strip()))).scalars().first()


async def _check_menu(r: ImportReader, row: dict[str, Any], errors: list[str]) -> tuple:
    for name in ("sku", "label_en", "label_km"):
        if not str(row.get(name) or "").strip():
            errors.append(f"{name} is required")
    _number(row, "price", errors)
    if row.get("station_code") and await r.station(row["station_code"]) is None:
        errors.append(f"Unknown station '{row['station_code']}'")
    return _key(row.get("sku")), _key(row.get("size_code") or DEFAULT_SIZE)


async def _check_recipe(r: ImportReader, row: dict[str, Any], errors: list[str]) -> tuple:
    if await r.size(row.get("variant_sku"), row.get("size_code")) is None:
        errors.append(f"Unknown menu size '{row.get('variant_sku')} {row.get('size_code') or ''}'".replace(" '", "'"))
    components = row.get("components")
    if not isinstance(components, list) or not components:
        errors.append("components are required")
        components = []
    for c in components:
        c = c if isinstance(c, dict) else {}
        ingredient = await r.ingredient(c.get("ingredient_sku"))
        if ingredient is None:
            errors.append(f"Missing ingredient SKU '{c.get('ingredient_sku') or ''}'")
            continue
        quantity = _number(c, "quantity", errors, default=0, above_zero=True)
        if quantity is not None:
            try:
                convert_to_base_unit(quantity, str(c.get("unit_code") or ingredient.base_unit), ingredient.base_unit)
            except AppError:
                errors.append(f"Unit '{c.get('unit_code')}' does not fit {ingredient.sku} ({ingredient.base_unit})")
    return _key(row.get("variant_sku")), _key(row.get("size_code"))


async def _check_inventory(r: ImportReader, row: dict[str, Any], errors: list[str]) -> tuple:
    if not _key(row.get("sku")):
        errors.append("sku is required")
    if row.get("base_unit") not in BASE_UNITS:
        errors.append("base_unit must be g, ml or pcs")
    known = await r.ingredient(row.get("sku"))
    if known is not None and row.get("base_unit") != known.base_unit:
        errors.append(f"{known.sku} is kept in {known.base_unit}")
    _number(row, "reorder_level", errors)
    _number(row, "purchase_pack", errors, above_zero=True)
    if row.get("opening_qty") is not None:
        _number(row, "opening_qty", errors, above_zero=True)
        if _number(row, "unit_cost", errors) is None:
            errors.append("unit_cost is required for opening stock")
        if not row.get("lot_code"):
            errors.append("lot_code is required for opening stock")
        location = await r.location(row.get("location_code"))
        if location is None or location.location_type not in {"store", "prep"}:
            errors.append(f"Unknown stock location '{row.get('location_code') or ''}'")
        if row.get("expiry"):
            try:
                date.fromisoformat(str(row["expiry"]))
            except ValueError:
                errors.append("expiry must be a date like 2026-12-31")
    return _key(row.get("sku")), str(row.get("location_code")), str(row.get("lot_code"))


async def validate_rows(db: AsyncSession, tenant_id: uuid.UUID, batch_type: str, rows: list[Any]) -> list[dict[str, Any]]:
    """Problems per row; an empty list means the whole batch may go live."""
    check = {"menu": _check_menu, "recipes": _check_recipe, "inventory": _check_inventory}[batch_type]
    reader = ImportReader(db, tenant_id)
    problems: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    if not rows:
        problems.append({"row": 0, "error": "The batch has no rows"})
    for index, row in enumerate(rows):
        errors: list[str] = []
        if not isinstance(row, dict):
            errors.append("The row cannot be read")
        else:
            key = await check(reader, row, errors)
            if key in seen:
                errors.append("The same record appears twice in this batch")
            seen.add(key)
        problems.extend({"row": index, "error": e} for e in errors)
    return problems


async def _write_menu(r: ImportReader, actor_id: uuid.UUID, row: dict[str, Any]) -> bool:
    item = await r.item(row["sku"])
    created = item is None
    if item is None:
        station = await r.station(row.get("station_code"))
        if station is None:
            raise AppError(409, "STATION_REQUIRED", "Set up a station before importing the menu.")
        item = MenuItem(
            tenant_id=r.tenant_id, created_by=actor_id, sku=_key(row["sku"]), category=str(row.get("category") or "Uncategorised"),
            label_en=str(row["label_en"]).strip(), label_km=str(row["label_km"]).strip(), station_id=station.id, active=True,
        )
        r.db.add(item)
        await r.db.flush()
    else:
        item.label_en, item.label_km = str(row["label_en"]).strip(), str(row["label_km"]).strip()
        item.category = str(row.get("category") or item.category)
    if row.get("price") is not None and (created or row.get("size_code")):
        code = str(row.get("size_code") or DEFAULT_SIZE)
        size = await r.size(row["sku"], code)
        if size is None:
            r.db.add(
                Variant(
                    tenant_id=r.tenant_id, created_by=actor_id, item_id=item.id, size_code=code, price=q_money(row["price"], "0.0001"),
                    currency=str(row.get("currency") or "USD"), available=True,
                )
            )
        elif row.get("size_code"):
            size.price = q_money(row["price"], "0.0001")
    await r.db.flush()
    return created


async def _write_recipe(r: ImportReader, actor_id: uuid.UUID, row: dict[str, Any]) -> bool:
    """A new draft revision for the recipe manager to publish; an identical latest revision is left as it is."""
    size = await r.size(row["variant_sku"], row.get("size_code"))
    wanted = []
    for c in row["components"]:
        ingredient = await r.ingredient(c["ingredient_sku"])
        wanted.append((ingredient.id, q_qty(c["quantity"]), str(c.get("unit_code") or ingredient.base_unit)))
    latest = (await r.db.execute(select(Recipe).where(Recipe.variant_id == size.id).order_by(Recipe.revision.desc()))).scalars().first()
    if latest is not None:
        have = (await r.db.execute(select(Component).where(Component.recipe_id == latest.id))).scalars().all()
        if sorted((str(c.ingredient_id), q_qty(c.quantity), c.unit_code) for c in have) == sorted((str(i), q, u) for i, q, u in wanted):
            return False
    recipe = Recipe(
        tenant_id=r.tenant_id, created_by=actor_id, variant_id=size.id, name=str(row.get("name") or f"{_key(row['variant_sku'])} {size.size_code}"),
        revision=latest.revision + 1 if latest else 1, servings=Decimal("1"), status="draft",
    )
    r.db.add(recipe)
    await r.db.flush()
    for ingredient_id, quantity, unit in wanted:
        r.db.add(Component(tenant_id=r.tenant_id, created_by=actor_id, recipe_id=recipe.id, ingredient_id=ingredient_id, quantity=quantity, unit_code=unit))
    await r.db.flush()
    return True


async def _write_inventory(r: ImportReader, actor_id: uuid.UUID, row: dict[str, Any]) -> bool:
    ingredient = await r.ingredient(row["sku"])
    created = ingredient is None
    if ingredient is None:
        ingredient = Ingredient(tenant_id=r.tenant_id, created_by=actor_id, sku=_key(row["sku"]), name=str(row.get("name") or _key(row["sku"])), base_unit=row["base_unit"])
        r.db.add(ingredient)
    elif row.get("name"):
        ingredient.name = str(row["name"])
    for name in ("reorder_level", "purchase_pack"):
        if row.get(name) is not None:
            setattr(ingredient, name, q_qty(row[name]))
    await r.db.flush()
    if row.get("opening_qty") is not None:
        await _open_stock(r, actor_id, ingredient, row)
    return created


async def _open_stock(r: ImportReader, actor_id: uuid.UUID, ingredient: Ingredient, row: dict[str, Any]) -> None:
    location = await r.location(row["location_code"])
    source = f"OPENING:{ingredient.sku}:{location.location_code}:{row['lot_code']}"[:128]
    if (await r.db.execute(select(Movement.id).where(Movement.source_ref == source))).first():
        return
    quantity, cost = q_qty(row["opening_qty"]), q_qty(row["unit_cost"])
    before = Decimal(str((await r.db.execute(select(func.coalesce(func.sum(Lot.current_qty), 0)).where(Lot.ingredient_id == ingredient.id))).scalar_one()))
    lot = Lot(
        tenant_id=r.tenant_id, created_by=actor_id, ingredient_id=ingredient.id, location_id=location.id, lot_code=str(row["lot_code"]),
        expiry=date.fromisoformat(str(row["expiry"])) if row.get("expiry") else None, state_code="eligible", unit_cost=cost, current_qty=quantity,
    )
    r.db.add(lot)
    await r.db.flush()
    r.db.add(Movement(tenant_id=r.tenant_id, created_by=actor_id, outlet_id=location.outlet_id, lot_id=lot.id, signed_qty=quantity, source_ref=source, event_type="opening"))
    ingredient.average_cost = q_qty((before * Decimal(str(ingredient.average_cost or 0)) + quantity * cost) / (before + quantity))
    value = q_money(quantity * cost, "0.0001")
    if value > 0:
        outlet = (await r.db.execute(select(Outlet).where(Outlet.id == location.outlet_id))).scalar_one()
        await post_balanced_journal(
            r.db, r.tenant_id, outlet.id, source, outlet.base_currency,
            compute_trading_date(datetime.now(timezone.utc), outlet.zone, outlet.trading_cutoff),
            [
                {"account_code": "130", "debit": value, "credit": Decimal("0"), "description": f"Opening stock {ingredient.sku}"},
                {"account_code": "301", "debit": Decimal("0"), "credit": value, "description": f"Opening stock {ingredient.sku}"},
            ],
            actor_id,
        )


async def commit_rows(db: AsyncSession, tenant_id: uuid.UUID, actor_id: uuid.UUID, batch_type: str, rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Write a checked batch. Returns how many records were new and how many already existed."""
    write = {"menu": _write_menu, "recipes": _write_recipe, "inventory": _write_inventory}[batch_type]
    reader = ImportReader(db, tenant_id)
    created = 0
    for row in rows:
        created += int(await write(reader, actor_id, row))
    return created, len(rows) - created
