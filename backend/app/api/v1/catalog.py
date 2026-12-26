from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, File, Header, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import apply_outlet_scope, check_row_version, entity_history_response, paginate_query, target_outlet_id
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user, require_permission
from app.core.exceptions import AppError
from app.models.bil_pay_fin import Check
from app.models.flr_ord_kds import OrderLine, Station
from app.models.iam_mnu_prc import Charge, MenuItem, ModifierGroup, Offer, Option, Outlet, Override, PriceBook, Variant
from app.schemas.common import ok, serialize_model
from app.services.common import check_idempotency, q_money, record_audit_event, save_idempotency
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Recipe
from app.services.menu_photos import delete_photo, read_photo, save_photo
from app.services.sold_out import sold_out_ids
from app.services.storage_service import MAX_UPLOAD_BYTES
from app.services.pos_engine import (
    effective_recipe,
    price_from_books,
    recalculate_check,
    resolve_active_recipe,
    validate_no_overlapping_price_book,
    within_daily_schedule,
)

router = APIRouter(tags=["M02 Menu & M03 Pricing"])


def _parse_dt(val: Any, default: datetime | None = None) -> datetime | None:
    if val is None or val == "":
        return default
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(val).replace("Z", "+00:00"))


def _require_not_negative(value: Any, field: str) -> Decimal:
    amount = Decimal(str(value))
    if amount < Decimal("0"):
        raise AppError(422, "NEGATIVE_AMOUNT", f"{field} cannot be negative.")
    return amount


def _check_prices(prices: dict[str, Any]) -> None:
    for key, value in prices.items():
        _require_not_negative(value, f"price for {key}")


def _utc(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _check_period(start: datetime | None, end: datetime | None) -> None:
    if start and end and _utc(end) <= _utc(start):
        raise AppError(422, "INVALID_PERIOD", "The end must be after the start.")


def _check_offer(off: Offer) -> None:
    _check_period(off.starts_at, off.ends_at)
    if Decimal(str(off.amount)) <= Decimal("0"):
        raise AppError(422, "INVALID_AMOUNT", "The offer amount must be more than zero.")
    if (off.eligibility or {}).get("discount_type") == "percent" and Decimal(str(off.amount)) > Decimal("100"):
        raise AppError(422, "INVALID_AMOUNT", "A percentage offer cannot exceed 100.")


def _check_charge(ch: Charge) -> None:
    if ch.charge_type not in {"service", "tax"} or ch.tax_mode not in {"inclusive", "exclusive"}:
        raise AppError(422, "INVALID_CHARGE", "A charge is 'service' or 'tax', and 'inclusive' or 'exclusive'.")
    if not Decimal("0") <= Decimal(str(ch.rate)) <= Decimal("1"):
        raise AppError(422, "INVALID_RATE", "The rate is a fraction between 0 and 1; 5% is 0.05.")


def _line_gross(ol: OrderLine) -> Decimal:
    """Unit price with its options, times the billed quantity."""
    options = sum(
        (Decimal(str(o.get("price_delta", 0))) * Decimal(str(o.get("quantity", 1))) for o in (ol.option_snapshot or {}).get("options", [])),
        Decimal("0"),
    )
    return q_money((Decimal(str(ol.unit_price)) + options) * Decimal(str(ol.billable_qty)))


def _require_override_view(ctx: CurrentUserContext) -> None:
    if not (ctx.can("PRC", "view") or ctx.can_view_bills):
        raise AppError(403, "PERMISSION_DENIED", "Insufficient permission to inspect overrides.")


# ─── Fast POS Menu Tree & Barcode Lookup (NFR-03, FR-009..FR-019) ──────────

@router.get("/menu/catalog")
async def get_pos_menu_catalog(
    channel: str = Query("takeaway"),
    outlet_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:V")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, {"outlet_id": outlet_id})
    now = datetime.now(timezone.utc)
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one_or_none() if oid else None
    items = (
        await db.execute(
            select(MenuItem)
            .where(MenuItem.tenant_id == ctx.tenant_id, MenuItem.active.is_(True))
            .order_by(MenuItem.category_sort.asc(), MenuItem.label_en.asc())
        )
    ).scalars().all()
    variants = (await db.execute(select(Variant).where(Variant.tenant_id == ctx.tenant_id))).scalars().all()
    groups = (
        await db.execute(
            select(ModifierGroup)
            .where(ModifierGroup.tenant_id == ctx.tenant_id, ModifierGroup.published.is_(True))
            .order_by(ModifierGroup.sort_order.asc())
        )
    ).scalars().all()
    options = (
        await db.execute(select(Option).where(Option.tenant_id == ctx.tenant_id, Option.active.is_(True)))
    ).scalars().all()
    stations = {s.id: s for s in (await db.execute(select(Station).where(Station.tenant_id == ctx.tenant_id))).scalars().all()}

    opts_by_group: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for o in options:
        opts_by_group.setdefault(o.group_id, []).append(serialize_model(o))

    groups_by_item: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for g in groups:
        gd = serialize_model(g)
        gd["options"] = opts_by_group.get(g.id, [])
        groups_by_item.setdefault(g.item_id, []).append(gd)

    vars_by_item: dict[uuid.UUID, list[Variant]] = {}
    for v in variants:
        vars_by_item.setdefault(v.item_id, []).append(v)

    # Loaded once for the whole menu; one query per size would make a 300-item menu slow (NFR-03)
    books = (
        await db.execute(
            select(PriceBook)
            .where(PriceBook.outlet_id == oid, PriceBook.channel == channel, PriceBook.published.is_(True))
            .order_by(PriceBook.priority.desc())
        )
    ).scalars().all()
    recipes_by_variant: dict[uuid.UUID, list[Recipe]] = {}
    for r in (
        await db.execute(
            select(Recipe).where(Recipe.variant_id.is_not(None), Recipe.status == "published").order_by(Recipe.revision.desc())
        )
    ).scalars():
        recipes_by_variant.setdefault(r.variant_id, []).append(r)

    ran_out = await sold_out_ids(db, outlet) if outlet else set()
    catalog: list[dict[str, Any]] = []
    for itm in items:
        avail = itm.availability or {}
        if avail.get("channels") and channel not in avail["channels"]:
            continue
        if outlet and avail.get("outlet_codes") and outlet.code not in avail["outlet_codes"]:
            continue
        if outlet and not within_daily_schedule(avail, outlet, now):
            continue
        v_list = []
        for v in vars_by_item.get(itm.id, []):
            vd = serialize_model(v)
            # Marked by the staff of this outlet; `available` is what a till may sell now
            vd["sold_out_here"] = v.available and v.id in ran_out
            vd["available"] = v.available and v.id not in ran_out
            vd["effective_price"] = float(price_from_books([b for b in books if b.currency == v.currency], v, now))
            rec = effective_recipe(recipes_by_variant.get(v.id, []), now)
            vd["recipe_id"] = str(rec.id) if rec else None
            vd["recipe_name"] = rec.name if rec else None
            v_list.append(vd)
        idict = serialize_model(itm)
        st = stations.get(itm.station_id)
        idict["station_name"] = st.name if st else "Bar"
        idict["station_code"] = st.code if st else "BAR"
        idict["variants"] = v_list
        idict["modifier_groups"] = groups_by_item.get(itm.id, [])
        catalog.append(idict)

    return ok(catalog)


# ─── M02 Menu Items (API-MNU-001..007) ─────────────────────────────────────

@router.get("/menu-items")
async def list_menu_items(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    category: str | None = None,
    active: bool | None = None,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id).order_by(MenuItem.category_sort.asc(), MenuItem.sku.asc())
    if category:
        stmt = stmt.where(MenuItem.category == category)
    if active is not None:
        stmt = stmt.where(MenuItem.active.is_(active))
    if q:
        stmt = stmt.where((MenuItem.label_en.ilike(f"%{q}%")) | (MenuItem.label_km.ilike(f"%{q}%")) | (MenuItem.sku.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/menu-items", status_code=201)
async def create_menu_item(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:C")),
    db: AsyncSession = Depends(get_db),
):
    sku = str(payload.get("sku") or "").strip().upper()
    label_en = str(payload.get("label_en") or "").strip()
    label_km = str(payload.get("label_km") or "").strip()
    active = bool(payload.get("active", True))
    # A draft may wait for its Khmer name, an item on sale may not (FR-009).
    if not sku or not label_en or not payload.get("station_id") or (active and not label_km):
        raise AppError(422, "VALIDATION_ERROR", "sku, label_en, label_km, and station_id are required (FR-009).")
    dup = (await db.execute(select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id, MenuItem.sku == sku))).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_SKU", f"Menu item SKU '{sku}' already exists.")
    st_id = uuid.UUID(str(payload["station_id"]))
    st = (await db.execute(select(Station).where(Station.id == st_id, Station.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not st:
        raise AppError(422, "INVALID_STATION", "Assigned preparation station does not exist (FR-009).")
    itm = MenuItem(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        sku=sku,
        category=str(payload.get("category") or "Coffee"),
        label_en=label_en,
        label_km=label_km,
        station_id=st_id,
        active=active,
        category_sort=int(payload.get("category_sort", 1)),
        availability=payload.get("availability") or {"channels": ["dine_in", "takeaway", "delivery"]},
    )
    db.add(itm)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MENU_ITEM_CREATED", str(itm.id), serialize_model(itm))
    await db.commit()
    return ok(serialize_model(itm))


@router.get("/menu-items/{item_id}")
async def get_menu_item(
    item_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:V")),
    db: AsyncSession = Depends(get_db),
):
    itm = (await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not itm:
        raise AppError(404, "NOT_FOUND", "Menu item not found.")
    variants = (await db.execute(select(Variant).where(Variant.item_id == itm.id))).scalars().all()
    groups = (await db.execute(select(ModifierGroup).where(ModifierGroup.item_id == itm.id).order_by(ModifierGroup.sort_order.asc()))).scalars().all()
    data = serialize_model(itm)
    data["variants"] = [serialize_model(v) for v in variants]
    data["modifier_groups"] = [serialize_model(g) for g in groups]
    return ok(data)


@router.patch("/menu-items/{item_id}")
async def update_menu_item(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:U")),
    db: AsyncSession = Depends(get_db),
):
    itm = (await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not itm:
        raise AppError(404, "NOT_FOUND", "Menu item not found.")
    check_row_version(itm, payload)
    for f in ("category", "label_en", "label_km", "active", "category_sort", "availability"):
        if f in payload and payload[f] is not None:
            setattr(itm, f, payload[f])
    if payload.get("station_id"):
        station = (await db.execute(select(Station).where(Station.id == uuid.UUID(str(payload["station_id"]))))).scalar_one_or_none()
        if not station:
            raise AppError(422, "INVALID_STATION", "Assigned preparation station does not exist (FR-009).")
        itm.station_id = station.id
    if itm.active and not (itm.label_en.strip() and itm.label_km.strip()):
        raise AppError(422, "BILINGUAL_LABELS_REQUIRED", "Both English and Khmer menu names are required (FR-009).")
    itm.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MENU_ITEM_UPDATED", str(itm.id), serialize_model(itm))
    await db.commit()
    return ok(serialize_model(itm))


async def _change_photo(db: AsyncSession, ctx: CurrentUserContext, item_id: uuid.UUID, raw: bytes | None) -> dict[str, Any]:
    itm = (await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not itm:
        raise AppError(404, "NOT_FOUND", "Menu item not found.")
    before = itm.photo
    itm.photo = await run_in_threadpool(save_photo, raw) if raw is not None else None
    itm.row_version += 1
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "MENU_PHOTO_CHANGED" if itm.photo else "MENU_PHOTO_REMOVED", str(itm.id), {"before": before, "after": itm.photo}
    )
    await db.commit()
    if before:
        await run_in_threadpool(delete_photo, before)
    return serialize_model(itm)


@router.post("/menu-items/{item_id}/photo")
async def upload_menu_photo(
    item_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:U")),
    db: AsyncSession = Depends(get_db),
):
    return ok(await _change_photo(db, ctx, item_id, await file.read(MAX_UPLOAD_BYTES + 1)))


@router.delete("/menu-items/{item_id}/photo")
async def remove_menu_photo(
    item_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:U")),
    db: AsyncSession = Depends(get_db),
):
    return ok(await _change_photo(db, ctx, item_id, None))


@router.get("/menu-photos/{name}")
def show_menu_photo(name: str):
    """Without sign-in, because a page cannot send one for a picture. A new picture gets a new name, so it may be kept for good."""
    return Response(
        content=read_photo(name),
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/menu-items/{item_id}/publish")
async def publish_menu_item(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-009 / WF-02: Publish bilingual menu item with active preparation destination."""
    itm = (await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not itm:
        raise AppError(404, "NOT_FOUND", "Menu item not found.")
    if not itm.label_en or not itm.label_km:
        raise AppError(422, "BILINGUAL_LABELS_REQUIRED", "Both English and Khmer menu names are required (FR-009).")
    st = (await db.execute(select(Station).where(Station.id == itm.station_id))).scalar_one_or_none()
    if not st or (not st.active and not st.fallback_printer):
        raise AppError(409, "STATION_UNAVAILABLE", "Assigned preparation station is inactive and has no fallback route (WF-02).")
    itm.active = True
    itm.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MENU_ITEM_PUBLISHED", str(itm.id), serialize_model(itm))
    await db.commit()
    return ok(serialize_model(itm))


@router.post("/menu-items/{item_id}/retire")
async def retire_menu_item(
    item_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-010 / AC-010: Retire dish from new orders while preserving historical checks & receipts."""
    itm = (await db.execute(select(MenuItem).where(MenuItem.id == item_id, MenuItem.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not itm:
        raise AppError(404, "NOT_FOUND", "Menu item not found.")
    itm.active = False
    itm.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MENU_ITEM_RETIRED", str(itm.id), serialize_model(itm))
    await db.commit()
    return ok(serialize_model(itm))


@router.get("/menu-items/{item_id}/history")
async def menu_item_history(
    item_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.menu_items:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, item_id)


# ─── M02 Variants (API-MNU-008..013) ───────────────────────────────────────

@router.get("/variants")
async def list_variants(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    item_id: uuid.UUID | None = None,
    barcode: str | None = None,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Variant).where(Variant.tenant_id == ctx.tenant_id).order_by(Variant.created_at.asc())
    if item_id:
        stmt = stmt.where(Variant.item_id == item_id)
    if barcode:
        stmt = stmt.where(Variant.barcode == barcode)
    if q:
        stmt = stmt.where((Variant.size_code.ilike(f"%{q}%")) | (Variant.barcode.ilike(f"%{q}%")) | (Variant.label_en.ilike(f"%{q}%")))
    result = await paginate_query(db, stmt, page, page_size)
    names = {str(i): label for i, label in (await db.execute(select(MenuItem.id, MenuItem.label_en).where(MenuItem.tenant_id == ctx.tenant_id))).all()}
    for row in result["items"]:
        row["item_label"] = names.get(str(row["item_id"]))
    return result


@router.post("/variants", status_code=201)
async def create_variant(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:C")),
    db: AsyncSession = Depends(get_db),
):
    iid = uuid.UUID(str(payload["item_id"]))
    scode = str(payload.get("size_code") or "STD").strip().upper()
    if not (await db.execute(select(MenuItem.id).where(MenuItem.id == iid))).first():
        raise AppError(422, "INVALID_ITEM", "Menu item does not exist.")
    _require_not_negative(payload.get("price", "0"), "price")
    dup = (await db.execute(select(Variant).where(Variant.item_id == iid, Variant.size_code == scode))).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_VARIANT", f"Variant size '{scode}' already exists for this item.")
    v = Variant(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        item_id=iid,
        size_code=scode,
        label_en=str(payload.get("label_en") or scode),
        label_km=str(payload.get("label_km") or scode),
        price=Decimal(str(payload.get("price", "0"))),
        currency=str(payload.get("currency") or "USD"),
        barcode=payload.get("barcode"),
        available=bool(payload.get("available", True)),
    )
    db.add(v)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "VARIANT_CREATED", str(v.id), serialize_model(v))
    await db.commit()
    return ok(serialize_model(v))


@router.get("/variants/{variant_id}")
async def get_variant(
    variant_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:V")),
    db: AsyncSession = Depends(get_db),
):
    v = (await db.execute(select(Variant).where(Variant.id == variant_id, Variant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not v:
        raise AppError(404, "NOT_FOUND", "Variant not found.")
    rec = await resolve_active_recipe(db, ctx.tenant_id, v.id)
    d = serialize_model(v)
    d["active_recipe"] = serialize_model(rec) if rec else None
    return ok(d)


@router.patch("/variants/{variant_id}")
async def update_variant(
    variant_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:U")),
    db: AsyncSession = Depends(get_db),
):
    v = (await db.execute(select(Variant).where(Variant.id == variant_id, Variant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not v:
        raise AppError(404, "NOT_FOUND", "Variant not found.")
    check_row_version(v, payload)
    before_price = str(v.price)
    for f in ("size_code", "label_en", "label_km", "currency", "barcode", "available"):
        if f in payload and payload[f] is not None:
            setattr(v, f, payload[f])
    if "price" in payload and payload["price"] is not None:
        v.price = _require_not_negative(payload["price"], "price")
    v.row_version += 1
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "VARIANT_PRICE_CHANGED" if str(v.price) != before_price else "VARIANT_UPDATED",
        str(v.id),
        {"before_price": before_price, "after_price": str(v.price), "available": v.available},
    )
    await db.commit()
    return ok(serialize_model(v))


@router.post("/variants/{variant_id}/activate")
async def activate_variant(
    variant_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:M")),
    db: AsyncSession = Depends(get_db),
):
    v = (await db.execute(select(Variant).where(Variant.id == variant_id, Variant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not v:
        raise AppError(404, "NOT_FOUND", "Variant not found.")
    v.available = bool(payload.get("available", True))
    v.row_version += 1
    rec = await resolve_active_recipe(db, ctx.tenant_id, v.id)
    await db.commit()
    d = serialize_model(v)
    d["resolved_recipe"] = serialize_model(rec) if rec else None
    return ok(d)


@router.get("/variants/{variant_id}/history")
async def variant_history(
    variant_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.variants:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, variant_id)


# ─── M02 Modifier Groups (API-MNU-014..019) ────────────────────────────────

@router.get("/modifier-groups")
async def list_modifier_groups(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    item_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(ModifierGroup).where(ModifierGroup.tenant_id == ctx.tenant_id).order_by(ModifierGroup.sort_order.asc())
    if item_id:
        stmt = stmt.where(ModifierGroup.item_id == item_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/modifier-groups", status_code=201)
async def create_modifier_group(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:C")),
    db: AsyncSession = Depends(get_db),
):
    min_c = int(payload.get("min_choices", 0))
    max_c = int(payload.get("max_choices", 1))
    if min_c < 0 or max_c < min_c:
        raise AppError(422, "INVALID_CARDINALITY", "max_choices must be >= min_choices >= 0.")
    mg = ModifierGroup(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        item_id=uuid.UUID(str(payload["item_id"])),
        group_name=str(payload["group_name"]),
        group_name_km=str(payload.get("group_name_km") or payload["group_name"]),
        min_choices=min_c,
        max_choices=max_c,
        sort_order=int(payload.get("sort_order", 1)),
        published=bool(payload.get("published", True)),
    )
    db.add(mg)
    await db.commit()
    return ok(serialize_model(mg))


@router.get("/modifier-groups/{group_id}")
async def get_modifier_group(
    group_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:V")),
    db: AsyncSession = Depends(get_db),
):
    mg = (await db.execute(select(ModifierGroup).where(ModifierGroup.id == group_id, ModifierGroup.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not mg:
        raise AppError(404, "NOT_FOUND", "Modifier group not found.")
    opts = (await db.execute(select(Option).where(Option.group_id == mg.id))).scalars().all()
    d = serialize_model(mg)
    d["options"] = [serialize_model(o) for o in opts]
    return ok(d)


@router.patch("/modifier-groups/{group_id}")
async def update_modifier_group(
    group_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:U")),
    db: AsyncSession = Depends(get_db),
):
    mg = (await db.execute(select(ModifierGroup).where(ModifierGroup.id == group_id, ModifierGroup.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not mg:
        raise AppError(404, "NOT_FOUND", "Modifier group not found.")
    check_row_version(mg, payload)
    for f in ("group_name", "group_name_km", "min_choices", "max_choices", "sort_order", "published"):
        if f in payload and payload[f] is not None:
            setattr(mg, f, payload[f])
    if mg.min_choices < 0 or mg.max_choices < mg.min_choices or mg.max_choices < 1:
        raise AppError(422, "INVALID_CARDINALITY", "max_choices must be >= min_choices >= 0.")
    mg.row_version += 1
    await db.commit()
    return ok(serialize_model(mg))


@router.post("/modifier-groups/{group_id}/publish")
async def publish_modifier_group(
    group_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:M")),
    db: AsyncSession = Depends(get_db),
):
    mg = (await db.execute(select(ModifierGroup).where(ModifierGroup.id == group_id, ModifierGroup.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not mg:
        raise AppError(404, "NOT_FOUND", "Modifier group not found.")
    active_options = (
        await db.execute(select(Option.id).where(Option.group_id == mg.id, Option.active.is_(True)))
    ).scalars().all()
    if len(active_options) < max(1, mg.min_choices):
        raise AppError(409, "NOT_ENOUGH_OPTIONS", "Add enough active options before publishing; guests could not complete this choice (FR-013).")
    mg.published = True
    mg.row_version += 1
    await db.commit()
    return ok(serialize_model(mg))


@router.get("/modifier-groups/{group_id}/history")
async def modifier_group_history(
    group_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.modifier_groups:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, group_id)


# ─── M02 Options (API-MNU-020..025) ────────────────────────────────────────

@router.get("/options")
async def list_options(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    group_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Option).where(Option.tenant_id == ctx.tenant_id).order_by(Option.created_at.asc())
    if group_id:
        stmt = stmt.where(Option.group_id == group_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/options", status_code=201)
async def create_option(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:C")),
    db: AsyncSession = Depends(get_db),
):
    ocode = str(payload["option_code"]).strip().upper()
    opt = Option(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        group_id=uuid.UUID(str(payload["group_id"])),
        option_code=ocode,
        label_en=str(payload.get("label_en") or ocode),
        label_km=str(payload.get("label_km") or ocode),
        price_delta=Decimal(str(payload.get("price_delta", "0"))),
        ingredient_delta=payload.get("ingredient_delta") or {},
        active=bool(payload.get("active", True)),
    )
    db.add(opt)
    await db.commit()
    return ok(serialize_model(opt))


@router.get("/options/{option_id}")
async def get_option(
    option_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:V")),
    db: AsyncSession = Depends(get_db),
):
    opt = (await db.execute(select(Option).where(Option.id == option_id, Option.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not opt:
        raise AppError(404, "NOT_FOUND", "Option not found.")
    return ok(serialize_model(opt))


@router.patch("/options/{option_id}")
async def update_option(
    option_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:U")),
    db: AsyncSession = Depends(get_db),
):
    opt = (await db.execute(select(Option).where(Option.id == option_id, Option.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not opt:
        raise AppError(404, "NOT_FOUND", "Option not found.")
    check_row_version(opt, payload)
    for f in ("option_code", "label_en", "label_km", "ingredient_delta", "active"):
        if f in payload and payload[f] is not None:
            setattr(opt, f, payload[f])
    if "price_delta" in payload and payload["price_delta"] is not None:
        opt.price_delta = Decimal(str(payload["price_delta"]))
    opt.row_version += 1
    await db.commit()
    return ok(serialize_model(opt))


@router.post("/options/{option_id}/activate")
async def activate_option(
    option_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:M")),
    db: AsyncSession = Depends(get_db),
):
    opt = (await db.execute(select(Option).where(Option.id == option_id, Option.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not opt:
        raise AppError(404, "NOT_FOUND", "Option not found.")
    opt.active = True
    opt.row_version += 1
    await db.commit()
    return ok(serialize_model(opt))


@router.get("/options/{option_id}/history")
async def option_history(
    option_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("mnu.options:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, option_id)


# ─── M03 Price Books (API-PRC-001..006) ────────────────────────────────────

@router.get("/price-books")
async def list_price_books(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: uuid.UUID | None = None,
    channel: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(PriceBook), PriceBook, ctx, str(outlet_id) if outlet_id else None).order_by(PriceBook.priority.desc())
    if channel:
        stmt = stmt.where(PriceBook.channel == channel)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/price-books", status_code=201)
async def create_price_book(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, payload)
    _check_prices(payload.get("prices") or {})
    pb = PriceBook(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        name=str(payload.get("name") or "Price Book"),
        channel=str(payload.get("channel") or "takeaway"),
        currency=str(payload.get("currency") or "USD"),
        valid_from=_parse_dt(payload.get("valid_from"), datetime.now(timezone.utc)),
        valid_until=_parse_dt(payload.get("valid_until")),
        priority=int(payload.get("priority", 1)),
        prices=payload.get("prices") or {},
        published=bool(payload.get("published", False)),
    )
    _check_period(pb.valid_from, pb.valid_until)
    db.add(pb)
    await db.flush()
    if pb.published:
        await validate_no_overlapping_price_book(db, pb)
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "PRICE_BOOK_CREATED", str(pb.id), serialize_model(pb), outlet_id=oid)
    await db.commit()
    return ok(serialize_model(pb))


@router.get("/price-books/{pb_id}")
async def get_price_book(
    pb_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:V")),
    db: AsyncSession = Depends(get_db),
):
    pb = (await db.execute(select(PriceBook).where(PriceBook.id == pb_id, PriceBook.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb:
        raise AppError(404, "NOT_FOUND", "Price book not found.")
    return ok(serialize_model(pb))


@router.patch("/price-books/{pb_id}")
async def update_price_book(
    pb_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:U")),
    db: AsyncSession = Depends(get_db),
):
    pb = (await db.execute(select(PriceBook).where(PriceBook.id == pb_id, PriceBook.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb:
        raise AppError(404, "NOT_FOUND", "Price book not found.")
    check_row_version(pb, payload)
    if payload.get("prices") is not None:
        _check_prices(payload["prices"])
    for f in ("name", "channel", "currency", "priority", "prices"):
        if f in payload and payload[f] is not None:
            setattr(pb, f, payload[f])
    if "valid_from" in payload and payload["valid_from"]:
        pb.valid_from = _parse_dt(payload["valid_from"])
    if "valid_until" in payload:
        pb.valid_until = _parse_dt(payload["valid_until"])
    _check_period(pb.valid_from, pb.valid_until)
    if pb.published:
        await validate_no_overlapping_price_book(db, pb)
    pb.row_version += 1
    await db.commit()
    return ok(serialize_model(pb))


@router.post("/price-books/{pb_id}/publish")
async def publish_price_book(
    pb_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-019, FR-020: Validate no overlapping identical-priority rule before publishing."""
    pb = (await db.execute(select(PriceBook).where(PriceBook.id == pb_id, PriceBook.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb:
        raise AppError(404, "NOT_FOUND", "Price book not found.")
    await validate_no_overlapping_price_book(db, pb)
    pb.published = True
    pb.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "PRICE_BOOK_PUBLISHED", str(pb.id), serialize_model(pb), outlet_id=pb.outlet_id)
    await db.commit()
    return ok(serialize_model(pb))


@router.get("/price-books/{pb_id}/history")
async def price_book_history(
    pb_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.price_books:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, pb_id)


# ─── M03 Offers (API-PRC-007..013) ─────────────────────────────────────────

@router.get("/offers")
async def list_offers(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Offer).where(Offer.tenant_id == ctx.tenant_id).order_by(Offer.starts_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/offers", status_code=201)
async def create_offer(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:C")),
    db: AsyncSession = Depends(get_db),
):
    code = str(payload["code"]).strip().upper()
    dup = (await db.execute(select(Offer).where(Offer.tenant_id == ctx.tenant_id, Offer.code == code))).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_OFFER", f"Offer '{code}' already exists.")
    now = datetime.now(timezone.utc)
    off = Offer(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        code=code,
        name=str(payload.get("name") or code),
        name_km=str(payload.get("name_km") or payload.get("name") or code),
        starts_at=_parse_dt(payload.get("starts_at"), now),
        ends_at=_parse_dt(payload.get("ends_at"), now + timedelta(days=365)),
        eligibility=payload.get("eligibility") or {"min_qty": 2},
        amount=Decimal(str(payload.get("amount", "1.00"))),
        stacking_code=str(payload.get("stacking_code") or "EXCLUSIVE").upper(),
        active=bool(payload.get("active", True)),
    )
    _check_offer(off)
    db.add(off)
    await db.commit()
    return ok(serialize_model(off))


@router.get("/offers/{offer_id}")
async def get_offer(
    offer_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:V")),
    db: AsyncSession = Depends(get_db),
):
    off = (await db.execute(select(Offer).where(Offer.id == offer_id, Offer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not off:
        raise AppError(404, "NOT_FOUND", "Offer not found.")
    return ok(serialize_model(off))


@router.patch("/offers/{offer_id}")
async def update_offer(
    offer_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:U")),
    db: AsyncSession = Depends(get_db),
):
    off = (await db.execute(select(Offer).where(Offer.id == offer_id, Offer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not off:
        raise AppError(404, "NOT_FOUND", "Offer not found.")
    check_row_version(off, payload)
    for f in ("name", "name_km", "eligibility", "stacking_code", "active"):
        if f in payload and payload[f] is not None:
            setattr(off, f, payload[f])
    if "amount" in payload and payload["amount"] is not None:
        off.amount = Decimal(str(payload["amount"]))
    if "starts_at" in payload and payload["starts_at"]:
        off.starts_at = _parse_dt(payload["starts_at"])
    if "ends_at" in payload and payload["ends_at"]:
        off.ends_at = _parse_dt(payload["ends_at"])
    _check_offer(off)
    off.row_version += 1
    await db.commit()
    return ok(serialize_model(off))


@router.post("/offers/{offer_id}/activate")
async def activate_offer(
    offer_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:M")),
    db: AsyncSession = Depends(get_db),
):
    off = (await db.execute(select(Offer).where(Offer.id == offer_id, Offer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not off:
        raise AppError(404, "NOT_FOUND", "Offer not found.")
    off.active = True
    off.row_version += 1
    await db.commit()
    return ok(serialize_model(off))


@router.post("/offers/{offer_id}/pause")
async def pause_offer(
    offer_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:M")),
    db: AsyncSession = Depends(get_db),
):
    off = (await db.execute(select(Offer).where(Offer.id == offer_id, Offer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not off:
        raise AppError(404, "NOT_FOUND", "Offer not found.")
    off.active = False
    off.row_version += 1
    await db.commit()
    return ok(serialize_model(off))


@router.get("/offers/{offer_id}/history")
async def offer_history(
    offer_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.offers:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, offer_id)


# ─── M03 Charges (API-PRC-014..019) ────────────────────────────────────────

@router.get("/charges")
async def list_charges(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Charge), Charge, ctx, str(outlet_id) if outlet_id else None).order_by(Charge.created_at.asc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/charges", status_code=201)
async def create_charge(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, payload)
    ch = Charge(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        name=str(payload.get("name") or payload.get("charge_type") or "Charge"),
        charge_type=str(payload.get("charge_type") or "service"),
        basis=str(payload.get("basis") or "discounted_base"),
        rate=Decimal(str(payload.get("rate", "0.05"))),
        tax_mode=str(payload.get("tax_mode") or "exclusive"),
        published=bool(payload.get("published", False)),
    )
    _check_charge(ch)
    db.add(ch)
    await db.commit()
    return ok(serialize_model(ch))


@router.get("/charges/{charge_id}")
async def get_charge(
    charge_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:V")),
    db: AsyncSession = Depends(get_db),
):
    ch = (await db.execute(select(Charge).where(Charge.id == charge_id, Charge.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ch:
        raise AppError(404, "NOT_FOUND", "Charge not found.")
    return ok(serialize_model(ch))


@router.patch("/charges/{charge_id}")
async def update_charge(
    charge_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:U")),
    db: AsyncSession = Depends(get_db),
):
    ch = (await db.execute(select(Charge).where(Charge.id == charge_id, Charge.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ch:
        raise AppError(404, "NOT_FOUND", "Charge not found.")
    check_row_version(ch, payload)
    for f in ("name", "charge_type", "basis", "tax_mode", "published"):
        if f in payload and payload[f] is not None:
            setattr(ch, f, payload[f])
    if "rate" in payload and payload["rate"] is not None:
        ch.rate = Decimal(str(payload["rate"]))
    _check_charge(ch)
    ch.row_version += 1
    await db.commit()
    return ok(serialize_model(ch))


@router.post("/charges/{charge_id}/publish")
async def publish_charge(
    charge_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:M")),
    db: AsyncSession = Depends(get_db),
):
    ch = (await db.execute(select(Charge).where(Charge.id == charge_id, Charge.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ch:
        raise AppError(404, "NOT_FOUND", "Charge not found.")
    ch.published = True
    ch.row_version += 1
    await db.commit()
    return ok(serialize_model(ch))


@router.get("/charges/{charge_id}/history")
async def charge_history(
    charge_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("prc.charges:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, charge_id)


# ─── M03 Overrides & Comps (API-PRC-020..026) ──────────────────────────────

@router.get("/overrides")
async def list_overrides(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_override_view(ctx)
    stmt = select(Override).where(Override.tenant_id == ctx.tenant_id).order_by(Override.created_at.desc())
    if status:
        stmt = stmt.where(Override.status == status)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/overrides", status_code=201)
async def create_override(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    FR-025, FR-026, FR-063:
    - Retain exact before_amount and after_amount.
    - Auto-approve only if within requester's discount_ceiling and not a full comp requiring supervisor;
      otherwise remain 'pending' until independent supervisor approves!
    """
    if not (ctx.can("PRC", "create") or ctx.can("ORD", "execute") or ctx.can("BIL", "update")):
        raise AppError(403, "PERMISSION_DENIED", "Cannot request price override or discount.")

    lid = uuid.UUID(str(payload["line_id"]))
    ol = (await db.execute(select(OrderLine).where(OrderLine.id == lid, OrderLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ol:
        raise AppError(404, "NOT_FOUND", "Order line not found.")

    chk = (await db.execute(select(Check).where(Check.order_id == ol.order_id, Check.parent_id.is_(None)))).scalars().first()
    if chk and chk.status not in {"open", "partially_paid"}:
        raise AppError(409, "CLOSED_CHECK_IMMUTABLE", "Prices can change only while the bill is open and not split (TS-086).")
    if ol.line_state == "voided":
        raise AppError(409, "INVALID_STATE", "A voided line has no price to change.")

    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Override or comp reason is required.")

    ov_type = str(payload.get("override_type") or "discount")
    live = (
        await db.execute(select(Override).where(Override.line_id == ol.id, Override.status.in_(["approved", "pending"])))
    ).scalars().all()
    if ol.is_comp or any(o.override_type == "comp" for o in live):
        raise AppError(409, "ALREADY_COMPED", "This item is already complimentary or waiting for that approval.")
    already = sum((Decimal(str(o.amount)) for o in live), Decimal("0"))
    line_gross = q_money(_line_gross(ol) - already)
    amt = line_gross if ov_type == "comp" else q_money(payload.get("amount", "0"))
    if amt <= Decimal("0") or amt > line_gross:
        raise AppError(422, "INVALID_OVERRIDE_AMOUNT", f"Override amount must be between 0.01 and {line_gross}.")

    before_amt = line_gross
    after_amt = q_money(line_gross - amt)
    ceiling = Decimal(str(ctx.user.discount_ceiling if ctx.user.discount_ceiling is not None else "1.00"))
    # The ceiling counts per bill: ten small discounts need the same approval as one large one (FR-025).
    own_total = (
        await db.execute(
            select(func.coalesce(func.sum(Override.amount), 0))
            .join(OrderLine, OrderLine.id == Override.line_id)
            .where(OrderLine.order_id == ol.order_id, Override.approved_by == ctx.user.id, Override.requested_by == ctx.user.id, Override.status == "approved")
        )
    ).scalar_one()
    auto_ok = (ov_type != "comp") and (Decimal(str(own_total)) + amt <= ceiling) and not bool(payload.get("force_approval", False))

    ov = Override(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        line_id=ol.id,
        requested_by=ctx.user.id,
        approved_by=ctx.user.id if auto_ok else None,
        override_type=ov_type,
        reason=reason,
        before_amount=before_amt,
        after_amount=after_amt,
        amount=amt,
        status="approved" if auto_ok else "pending",
    )
    db.add(ov)
    await db.flush()
    if auto_ok and chk and chk.status in {"open", "partially_paid"}:
        await recalculate_check(db, chk)

    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "OVERRIDE_REQUESTED",
        str(ov.id),
        serialize_model(ov),
        outlet_id=ctx.active_outlet_id,
    )
    await db.commit()
    return ok(serialize_model(ov))


@router.get("/overrides/{override_id}")
async def get_override(
    override_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ov = (await db.execute(select(Override).where(Override.id == override_id, Override.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ov:
        raise AppError(404, "NOT_FOUND", "Override not found.")
    _require_override_view(ctx)
    return ok(serialize_model(ov))


@router.patch("/overrides/{override_id}")
async def update_override(
    override_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("prc.overrides:U")),
    db: AsyncSession = Depends(get_db),
):
    ov = (await db.execute(select(Override).where(Override.id == override_id, Override.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ov:
        raise AppError(404, "NOT_FOUND", "Override not found.")
    if ov.status != "pending":
        raise AppError(409, "INVALID_STATE", "Only pending overrides can be modified.")
    check_row_version(ov, payload)
    if "reason" in payload and payload["reason"]:
        ov.reason = str(payload["reason"])
    if "amount" in payload and payload["amount"] is not None:
        if ov.override_type == "comp" or not Decimal("0") < q_money(payload["amount"]) <= Decimal(str(ov.before_amount)):
            raise AppError(422, "INVALID_OVERRIDE_AMOUNT", f"Override amount must be between 0.01 and {q_money(ov.before_amount)}.")
        ov.amount = q_money(payload["amount"])
        ov.after_amount = q_money(Decimal(str(ov.before_amount)) - ov.amount)
    ov.row_version += 1
    await db.commit()
    return ok(serialize_model(ov))


@router.post("/overrides/{override_id}/approve")
async def approve_override(
    override_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("prc.overrides:A")),
    db: AsyncSession = Depends(get_db),
):
    """FR-025, FR-063, SEC-05: Independent supervisor approval for discount/comp."""
    cached = await check_idempotency(db, ctx.tenant_id, f"override_approve:{override_id}", idempotency_key, payload)
    if cached is not None:
        return cached

    ov = (await db.execute(select(Override).where(Override.id == override_id, Override.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ov:
        raise AppError(404, "NOT_FOUND", "Override not found.")
    if ov.status != "pending":
        raise AppError(409, "INVALID_STATE", f"Override is already '{ov.status}'.")
    if ov.requested_by == ctx.user.id:
        raise AppError(409, "SEPARATION_OF_DUTIES", "Requester cannot independently approve their own override above ceiling (FR-025 / SEC-05).")

    ol = (await db.execute(select(OrderLine).where(OrderLine.id == ov.line_id))).scalar_one()
    chk = (await db.execute(select(Check).where(Check.order_id == ol.order_id, Check.parent_id.is_(None)))).scalars().first()
    if ol.line_state == "voided" or (chk and chk.status not in {"open", "partially_paid"}):
        raise AppError(409, "CLOSED_CHECK_IMMUTABLE", "The bill was paid or split meanwhile; reject this request (TS-086).")
    ov.status = "approved"
    ov.approved_by = ctx.user.id
    ov.row_version += 1
    if ov.override_type == "comp":
        ol.is_comp = True
    if chk:
        await recalculate_check(db, chk)
        if Decimal(str(chk.paid_total)) > Decimal(str(chk.total)):
            raise AppError(409, "PAID_PORTION_PROTECTED", "The guest already paid more than the reduced total; refund first (FR-060).")

    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "OVERRIDE_APPROVED",
        str(ov.id),
        {
            "initiator": str(ov.requested_by),
            "approver": str(ctx.user.id),
            "override_type": ov.override_type,
            "before_amount": str(ov.before_amount),
            "after_amount": str(ov.after_amount),
            "amount": str(ov.amount),
            "reason": ov.reason,
        },
        outlet_id=ctx.active_outlet_id,
    )
    res = ok(serialize_model(ov))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"override_approve:{override_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/overrides/{override_id}/reject")
async def reject_override(
    override_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("prc.overrides:A")),
    db: AsyncSession = Depends(get_db),
):
    ov = (await db.execute(select(Override).where(Override.id == override_id, Override.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ov:
        raise AppError(404, "NOT_FOUND", "Override not found.")
    if ov.status != "pending":
        raise AppError(409, "INVALID_STATE", "Only pending overrides can be rejected.")
    ov.status = "rejected"
    ov.approved_by = ctx.user.id
    ov.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "OVERRIDE_REJECTED", str(ov.id), serialize_model(ov))
    await db.commit()
    return ok(serialize_model(ov))


@router.get("/overrides/{override_id}/history")
async def override_history(
    override_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_override_view(ctx)
    return await entity_history_response(db, ctx.tenant_id, override_id)
