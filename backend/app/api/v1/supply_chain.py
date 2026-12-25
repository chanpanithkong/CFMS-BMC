from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Header, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import apply_outlet_scope, check_row_version, entity_history_response, paginate_query, target_outlet_id
from app.core.database import get_db
from app.core.deps import CurrentUserContext, require_permission
from app.core.exceptions import AppError
from app.models.iam_mnu_prc import Outlet
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    Adjustment,
    Component,
    Count,
    CountLine,
    GoodsReceipt,
    Ingredient,
    Location,
    Lot,
    Movement,
    PrepBatch,
    PurchaseOrder,
    Recipe,
    Supplier,
    Transfer,
    UsageEvent,
    Waste,
)
from app.schemas.common import ok, page_response, serialize_model
from app.services.common import (
    check_idempotency,
    compute_trading_date,
    convert_to_base_unit,
    next_document_number,
    post_balanced_journal,
    q_money,
    q_qty,
    record_audit_event,
    save_idempotency,
)

router = APIRouter(tags=["M09 Recipes, M10 Inventory, M11 Purchasing & M12 Counts"])


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _mask_cost_dict(d: dict[str, Any], ctx: CurrentUserContext) -> dict[str, Any]:
    if not ctx.can_view_cost:
        for k in ("average_cost", "average_cost_str", "unit_cost", "unit_cost_str", "total_cost", "total_cost_str", "cost_amount", "cost_amount_str"):
            if k in d:
                d[k] = None
    return d


# ─── Shared stock rules ────────────────────────────────────────────────────

def _parse_ts(value: Any) -> datetime | None:
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


async def _trading_today(db: AsyncSession, outlet_id: uuid.UUID) -> date:
    outlet = (await db.execute(select(Outlet).where(Outlet.id == outlet_id))).scalar_one()
    return compute_trading_date(zone_name=outlet.zone, cutoff_hhmm=outlet.trading_cutoff)


def _is_usable(lot: Lot, today: date) -> bool:
    """FR-084: only eligible lots that are in date and already released count as available."""
    released = _as_utc(lot.eligible_from)
    return (
        lot.state_code == "eligible"
        and (lot.expiry is None or lot.expiry >= today)
        and (released is None or released <= datetime.now(timezone.utc))
    )


async def _take_first_expiring(
    db: AsyncSession, ingredient: Ingredient, location_ids: list[uuid.UUID], quantity: Decimal, today: date
) -> list[tuple[Lot, Decimal]]:
    """FR-083: take stock from the earliest expiring usable lots; nothing changes when there is not enough."""
    lots = (
        await db.execute(
            select(Lot).where(Lot.location_id.in_(location_ids), Lot.ingredient_id == ingredient.id, Lot.current_qty > 0).with_for_update()
        )
    ).scalars().all()
    usable = sorted((x for x in lots if _is_usable(x, today)), key=lambda x: (x.expiry or date.max, str(x.received_at), str(x.id)))
    plan: list[tuple[Lot, Decimal]] = []
    missing = quantity
    for lot in usable:
        if missing <= Decimal("0"):
            break
        take = min(Decimal(str(lot.current_qty)), missing)
        plan.append((lot, take))
        missing = q_qty(missing - take)
    if missing > Decimal("0"):
        raise AppError(409, "INGREDIENT_SHORTAGE", f"Short by {missing.normalize():f} {ingredient.base_unit} of {ingredient.name}.")
    for lot, take in plan:
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) - take)
        lot.row_version += 1
    return plan


async def _refresh_average_cost(db: AsyncSession, ingredient_id: uuid.UUID) -> None:
    """Average cost of what is on hand, weighted by quantity."""
    rows = (
        await db.execute(
            select(Lot.current_qty, Lot.unit_cost).where(Lot.ingredient_id == ingredient_id, Lot.current_qty > 0).execution_options(all_outlets=True)
        )
    ).all()
    quantity = sum((Decimal(str(q)) for q, _ in rows), Decimal("0"))
    if quantity > Decimal("0"):
        value = sum((Decimal(str(q)) * Decimal(str(c)) for q, c in rows), Decimal("0"))
        ing = (await db.execute(select(Ingredient).where(Ingredient.id == ingredient_id))).scalar_one()
        ing.average_cost = (value / quantity).quantize(Decimal("0.000001"))


async def _lot_outlet_id(db: AsyncSession, lot: Lot) -> uuid.UUID:
    return (await db.execute(select(Location.outlet_id).where(Location.id == lot.location_id))).scalar_one()


async def _require_draft_recipe(db: AsyncSession, recipe_id: uuid.UUID) -> Recipe:
    rec = (await db.execute(select(Recipe).where(Recipe.id == recipe_id))).scalar_one_or_none()
    if not rec:
        raise AppError(404, "NOT_FOUND", "Recipe not found.")
    if rec.status != "draft":
        raise AppError(409, "RECIPE_PUBLISHED_IMMUTABLE", "Create a new recipe revision to change its ingredients (FR-073).")
    return rec


# ─── M09 Recipes (API-REC-001..007) ────────────────────────────────────────

async def _validate_no_overlapping_recipe(db: AsyncSession, rec: Recipe) -> None:
    """FR-074 / AC-074 / BR-REC-01: Prevent two effective published recipes for the same variant and time."""
    if not rec.variant_id:
        return
    others = (
        await db.execute(
            select(Recipe).where(
                Recipe.tenant_id == rec.tenant_id,
                Recipe.variant_id == rec.variant_id,
                Recipe.status == "published",
                Recipe.id != rec.id,
            )
        )
    ).scalars().all()
    s1 = _as_utc(rec.valid_from)
    e1 = _as_utc(rec.valid_until)
    for o in others:
        s2 = _as_utc(o.valid_from)
        e2 = _as_utc(o.valid_until)
        cond1 = e2 is None or (s1 is not None and s1 < e2)
        cond2 = e1 is None or (s2 is not None and s2 < e1)
        if cond1 and cond2:
            raise AppError(
                409,
                "OVERLAPPING_RECIPE_VERSION",
                "Cannot publish two overlapping live recipes for the same variant (FR-074 / AC-074).",
            )


@router.get("/recipes")
async def list_recipes(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    variant_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Recipe).where(Recipe.tenant_id == ctx.tenant_id).order_by(Recipe.created_at.desc())
    if variant_id:
        stmt = stmt.where(Recipe.variant_id == variant_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/recipes", status_code=201)
async def create_recipe(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:C")),
    db: AsyncSession = Depends(get_db),
):
    vid = uuid.UUID(str(payload["variant_id"])) if payload.get("variant_id") else None
    out_ing = uuid.UUID(str(payload["output_ingredient_id"])) if payload.get("output_ingredient_id") else None
    next_rev = int(payload.get("revision", 1))
    if not vid and not out_ing:
        raise AppError(422, "RECIPE_TARGET_REQUIRED", "A recipe belongs to a menu size or to a prepared ingredient.")
    if q_qty(payload.get("servings", 1)) <= Decimal("0"):
        raise AppError(422, "INVALID_SERVINGS", "Servings must be more than zero.")
    if vid and "revision" not in payload:
        max_r = (await db.execute(select(func.coalesce(func.max(Recipe.revision), 0)).where(Recipe.variant_id == vid))).scalar_one()
        next_rev = int(max_r) + 1

    rec = Recipe(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        variant_id=vid,
        output_ingredient_id=out_ing,
        name=str(payload.get("name") or f"Recipe v{next_rev}"),
        revision=next_rev,
        servings=q_qty(payload.get("servings", 1)),
        valid_from=(
            datetime.fromisoformat(str(payload["valid_from"]).replace("Z", "+00:00"))
            if payload.get("valid_from")
            else datetime.now(timezone.utc)
        ),
        valid_until=(
            datetime.fromisoformat(str(payload["valid_until"]).replace("Z", "+00:00"))
            if payload.get("valid_until")
            else None
        ),
        yield_unit=str(payload.get("yield_unit") or "serving"),
        # Always a draft first; it goes live through publish, once it has ingredients (FR-074).
        status="draft",
    )
    db.add(rec)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "RECIPE_CREATED", str(rec.id), serialize_model(rec))
    await db.commit()
    return ok(serialize_model(rec))


@router.get("/recipes/{recipe_id}")
async def get_recipe(
    recipe_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:V")),
    db: AsyncSession = Depends(get_db),
):
    rec = (await db.execute(select(Recipe).where(Recipe.id == recipe_id, Recipe.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rec:
        raise AppError(404, "NOT_FOUND", "Recipe not found.")
    comps = (await db.execute(select(Component).where(Component.recipe_id == rec.id))).scalars().all()
    d = serialize_model(rec)
    d["components"] = [serialize_model(c) for c in comps]
    return ok(d)


@router.patch("/recipes/{recipe_id}")
async def update_recipe(
    recipe_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:U")),
    db: AsyncSession = Depends(get_db),
):
    """FR-073 / BR-REC-01: Published recipes must be versioned rather than mutating historical ingredient requirements."""
    rec = (await db.execute(select(Recipe).where(Recipe.id == recipe_id, Recipe.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rec:
        raise AppError(404, "NOT_FOUND", "Recipe not found.")
    check_row_version(rec, payload)
    for f in ("name", "yield_unit"):
        if f in payload and payload[f] is not None:
            setattr(rec, f, payload[f])
    if "servings" in payload and payload["servings"] is not None:
        if rec.status == "published":
            raise AppError(409, "RECIPE_PUBLISHED_IMMUTABLE", "Create a new recipe revision before changing published recipe yields (FR-073).")
        rec.servings = q_qty(payload["servings"])
    if "valid_until" in payload:
        rec.valid_until = datetime.fromisoformat(str(payload["valid_until"]).replace("Z", "+00:00")) if payload["valid_until"] else None
    rec.row_version += 1
    await db.commit()
    return ok(serialize_model(rec))


@router.post("/recipes/{recipe_id}/publish")
async def publish_recipe(
    recipe_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:M")),
    db: AsyncSession = Depends(get_db),
):
    rec = (await db.execute(select(Recipe).where(Recipe.id == recipe_id, Recipe.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rec:
        raise AppError(404, "NOT_FOUND", "Recipe not found.")
    if rec.status != "draft":
        raise AppError(409, "INVALID_STATE", f"A {rec.status} recipe cannot be published; create a new revision (FR-073).")
    if not (await db.execute(select(Component.id).where(Component.recipe_id == rec.id).limit(1))).first():
        raise AppError(409, "RECIPE_HAS_NO_INGREDIENTS", "Add at least one ingredient before publishing.")
    if payload.get("auto_retire_prior") and rec.variant_id:
        priors = (
            await db.execute(
                select(Recipe).where(Recipe.variant_id == rec.variant_id, Recipe.status == "published", Recipe.id != rec.id)
            )
        ).scalars().all()
        now = datetime.now(timezone.utc)
        if _as_utc(rec.valid_from) < now:
            rec.valid_from = now
        for p in priors:
            # A new version planned for later leaves the current one in use until then.
            if _as_utc(rec.valid_from) <= now:
                p.status = "retired"
            p.valid_until = rec.valid_from
            p.row_version += 1
        await db.flush()
    await _validate_no_overlapping_recipe(db, rec)
    rec.status = "published"
    rec.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "RECIPE_PUBLISHED", str(rec.id), serialize_model(rec))
    await db.commit()
    return ok(serialize_model(rec))


@router.post("/recipes/{recipe_id}/retire")
async def retire_recipe(
    recipe_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:M")),
    db: AsyncSession = Depends(get_db),
):
    rec = (await db.execute(select(Recipe).where(Recipe.id == recipe_id, Recipe.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rec:
        raise AppError(404, "NOT_FOUND", "Recipe not found.")
    if rec.status != "published":
        raise AppError(409, "INVALID_STATE", "Only a published recipe can be retired.")
    rec.status = "retired"
    rec.valid_until = datetime.now(timezone.utc)
    rec.row_version += 1
    await db.commit()
    return ok(serialize_model(rec))


@router.get("/recipes/{recipe_id}/history")
async def recipe_history(
    recipe_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.recipes:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, recipe_id)


# ─── M09 Components (API-REC-008..013) ─────────────────────────────────────

@router.get("/components")
async def list_components(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    recipe_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rec.components:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Component).where(Component.tenant_id == ctx.tenant_id).order_by(Component.created_at.asc())
    if recipe_id:
        stmt = stmt.where(Component.recipe_id == recipe_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/components", status_code=201)
async def create_component(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.components:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-075, FR-076, AC-075, AC-076: Validate unit conversion against ingredient base_unit (reject g -> ml!)."""
    rid = uuid.UUID(str(payload["recipe_id"]))
    iid = uuid.UUID(str(payload["ingredient_id"]))
    rec = (await db.execute(select(Recipe).where(Recipe.id == rid, Recipe.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == iid, Ingredient.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not rec or not ing:
        raise AppError(404, "NOT_FOUND", "Recipe or ingredient not found.")

    await _require_draft_recipe(db, rid)
    qty = q_qty(payload["quantity"])
    if qty <= Decimal("0") or Decimal(str(payload.get("loss_factor") or 0)) < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Quantity must be more than zero and the loss factor cannot be negative.")
    unit_code = str(payload.get("unit_code") or ing.base_unit)
    base_qty = convert_to_base_unit(qty, unit_code, ing.base_unit)

    comp = Component(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        recipe_id=rec.id,
        ingredient_id=ing.id,
        quantity=qty,
        unit_code=unit_code,
        loss_factor=Decimal(str(payload.get("loss_factor", "0"))),
    )
    db.add(comp)
    await db.commit()
    d = serialize_model(comp)
    d["converted_base_qty"] = float(base_qty)
    d["base_unit"] = ing.base_unit
    return ok(d)


@router.get("/components/{comp_id}")
async def get_component(
    comp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.components:V")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Component).where(Component.id == comp_id, Component.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Component not found.")
    return ok(serialize_model(c))


@router.patch("/components/{comp_id}")
async def update_component(
    comp_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.components:U")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Component).where(Component.id == comp_id, Component.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Component not found.")
    check_row_version(c, payload)
    await _require_draft_recipe(db, c.recipe_id)
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == c.ingredient_id))).scalar_one()
    new_qty = q_qty(payload.get("quantity", c.quantity))
    if new_qty <= Decimal("0") or Decimal(str(payload.get("loss_factor") or 0)) < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Quantity must be more than zero and the loss factor cannot be negative.")
    new_unit = str(payload.get("unit_code") or c.unit_code)
    convert_to_base_unit(new_qty, new_unit, ing.base_unit)
    c.quantity = new_qty
    c.unit_code = new_unit
    if "loss_factor" in payload and payload["loss_factor"] is not None:
        c.loss_factor = Decimal(str(payload["loss_factor"]))
    c.row_version += 1
    await db.commit()
    return ok(serialize_model(c))


@router.post("/components/{comp_id}/validate")
async def validate_component(
    comp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.components:M")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Component).where(Component.id == comp_id, Component.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Component not found.")
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == c.ingredient_id))).scalar_one()
    base_qty = convert_to_base_unit(c.quantity, c.unit_code, ing.base_unit)
    d = serialize_model(c)
    d["converted_base_qty"] = float(base_qty)
    d["base_unit"] = ing.base_unit
    return ok(d)


@router.get("/components/{comp_id}/history")
async def component_history(
    comp_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.components:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, comp_id)


async def _require_stock_location(db: AsyncSession, location_id: uuid.UUID, outlet_id: uuid.UUID | None = None) -> Location:
    loc = (await db.execute(select(Location).where(Location.id == location_id))).scalar_one_or_none()
    if not loc or (outlet_id and loc.outlet_id != outlet_id):
        raise AppError(404, "LOCATION_NOT_FOUND", "Stock location not found at this outlet.")
    if not loc.active or loc.location_type not in {"store", "prep"}:
        raise AppError(409, "LOCATION_NOT_USABLE", "Choose an active store or prep location (FR-087).")
    return loc


# ─── M09 Prep Batches (API-REC-014..020) ───────────────────────────────────

@router.get("/prep-batches")
async def list_prep_batches(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(PrepBatch), PrepBatch, ctx, outlet_id).order_by(PrepBatch.created_at.desc())
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _mask_cost_dict(serialize_model(r), ctx))


@router.post("/prep-batches", status_code=201)
async def create_prep_batch(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:C")),
    db: AsyncSession = Depends(get_db),
):
    actual = q_qty(payload.get("actual_yield", 0))
    if actual <= Decimal("0"):
        raise AppError(422, "ZERO_BATCH_YIELD", "Prep batch actual_yield must be strictly positive (WF-10 / Section 17).")
    if q_qty(payload.get("planned_yield", actual)) <= Decimal("0") or Decimal(str(payload.get("total_cost") or 0)) < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Planned yield must be more than zero and cost cannot be negative.")
    recipe = (await db.execute(select(Recipe).where(Recipe.id == uuid.UUID(str(payload["recipe_id"]))))).scalar_one_or_none()
    if not recipe or recipe.status != "published" or not recipe.output_ingredient_id:
        raise AppError(422, "INVALID_BATCH_RECIPE", "Choose a published recipe that produces a prepared ingredient (FR-077).")
    oid = target_outlet_id(ctx, payload)
    if payload.get("location_id"):
        await _require_stock_location(db, uuid.UUID(str(payload["location_id"])), oid)
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "BAT")

    pb = PrepBatch(
        tenant_id=ctx.tenant_id,
        outlet_id=oid,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="draft",
        recipe_id=uuid.UUID(str(payload["recipe_id"])),
        location_id=uuid.UUID(str(payload["location_id"])) if payload.get("location_id") else None,
        planned_yield=q_qty(payload.get("planned_yield", actual)),
        actual_yield=actual,
        total_cost=Decimal(str(payload.get("total_cost", "0"))),
    )
    db.add(pb)
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(pb), ctx))


@router.get("/prep-batches/{batch_id}")
async def get_prep_batch(
    batch_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:V")),
    db: AsyncSession = Depends(get_db),
):
    pb = (await db.execute(select(PrepBatch).where(PrepBatch.id == batch_id, PrepBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb:
        raise AppError(404, "NOT_FOUND", "Prep batch not found.")
    return ok(_mask_cost_dict(serialize_model(pb), ctx))


@router.patch("/prep-batches/{batch_id}")
async def update_prep_batch(
    batch_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:U")),
    db: AsyncSession = Depends(get_db),
):
    pb = (await db.execute(select(PrepBatch).where(PrepBatch.id == batch_id, PrepBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb or pb.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft prep batches can be edited.")
    check_row_version(pb, payload)
    if "actual_yield" in payload and payload["actual_yield"] is not None:
        ay = q_qty(payload["actual_yield"])
        if ay <= Decimal("0"):
            raise AppError(422, "ZERO_BATCH_YIELD", "Actual yield must be positive.")
        pb.actual_yield = ay
    pb.row_version += 1
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(pb), ctx))


@router.post("/prep-batches/{batch_id}/post")
async def post_prep_batch(
    batch_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-REC-018 / FR-077, FR-078, WF-10, TS-035, TS-077:
    - Consume source lots and create actual prepared output lot atomically.
    - Prepared unit cost = total_cost / actual_yield (e.g. $4.50 / 900 ml = $0.005/ml).
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"prep_batch_post:{batch_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    pb = (await db.execute(select(PrepBatch).where(PrepBatch.id == batch_id, PrepBatch.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not pb:
        raise AppError(404, "NOT_FOUND", "Prep batch not found.")
    if pb.status == "posted":
        return ok(_mask_cost_dict(serialize_model(pb), ctx))
    if pb.status != "draft":
        raise AppError(409, "INVALID_STATE", "A reversed batch cannot be posted again; record a new batch.")
    if Decimal(str(pb.actual_yield)) <= Decimal("0"):
        raise AppError(422, "ZERO_BATCH_YIELD", "Zero output cannot create a sellable batch (WF-10).")

    rec = (await db.execute(select(Recipe).where(Recipe.id == pb.recipe_id))).scalar_one()
    oid = pb.outlet_id or ctx.active_outlet_id
    loc = (
        (await db.execute(select(Location).where(Location.id == pb.location_id))).scalar_one_or_none()
        if pb.location_id
        else (
            await db.execute(
                select(Location)
                .where(Location.outlet_id == oid, Location.location_type.in_(["prep", "store"]), Location.active.is_(True))
                .order_by(Location.location_type.asc(), Location.location_code.asc())
            )
        ).scalars().first()
    )
    if not loc:
        raise AppError(409, "LOCATION_REQUIRED", "No stock location found for prep batch output.")

    comps = (await db.execute(select(Component).where(Component.recipe_id == rec.id))).scalars().all()
    total_input_cost = Decimal(str(pb.total_cost))
    now = datetime.now(timezone.utc)

    if comps:
        calc_cost = Decimal("0")
        today = await _trading_today(db, oid)
        source_ids = list(
            (
                await db.execute(
                    select(Location.id).where(Location.outlet_id == oid, Location.location_type.in_(["prep", "store"]), Location.active.is_(True))
                )
            ).scalars()
        )
        scale = Decimal(str(pb.planned_yield)) / Decimal(str(rec.servings)) if Decimal(str(rec.servings)) > 0 else Decimal("1")
        for comp in comps:
            ing = (await db.execute(select(Ingredient).where(Ingredient.id == comp.ingredient_id))).scalar_one()
            loss = Decimal("1") + Decimal(str(comp.loss_factor or 0))
            req = q_qty(convert_to_base_unit(comp.quantity, comp.unit_code, ing.base_unit) * scale * loss)
            for l, take in await _take_first_expiring(db, ing, source_ids, req, today):
                mov = Movement(
                    tenant_id=ctx.tenant_id,
                    outlet_id=oid,
                    created_by=ctx.user.id,
                    lot_id=l.id,
                    signed_qty=-take,
                    source_ref=pb.doc_no,
                    event_type="batch_input",
                    occurred_at=now,
                )
                db.add(mov)
                await db.flush()
                db.add(
                    UsageEvent(
                        tenant_id=ctx.tenant_id,
                        outlet_id=oid,
                        created_by=ctx.user.id,
                        batch_id=pb.id,
                        ingredient_id=ing.id,
                        lot_id=l.id,
                        quantity=take,
                        unit_cost=l.unit_cost,
                        event_key=f"batch:{pb.id}:{comp.id}:{l.id}",
                        component_id=comp.id,
                        movement_id=mov.id,
                    )
                )
                calc_cost += take * Decimal(str(l.unit_cost))
        total_input_cost = calc_cost
    elif payload.get("total_cost") is not None:
        # Only a recipe without listed ingredients relies on a typed cost; otherwise the lots decide it (FR-078).
        total_input_cost = Decimal(str(payload["total_cost"]))

    unit_cost = (total_input_cost / Decimal(str(pb.actual_yield))).quantize(Decimal("0.000001"))

    out_ing_id = rec.output_ingredient_id
    if out_ing_id:
        out_lot = Lot(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            ingredient_id=out_ing_id,
            location_id=loc.id,
            lot_code=f"BATCH-{pb.doc_no}",
            received_at=now,
            state_code="eligible",
            unit_cost=unit_cost,
            eligible_from=now,
            current_qty=pb.actual_yield,
        )
        db.add(out_lot)
        await db.flush()
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=oid,
                created_by=ctx.user.id,
                lot_id=out_lot.id,
                signed_qty=pb.actual_yield,
                source_ref=pb.doc_no,
                event_type="batch_output",
                occurred_at=now,
            )
        )
        pb.output_lot_id = out_lot.id
        await _refresh_average_cost(db, out_ing_id)

    pb.total_cost = total_input_cost
    pb.unit_cost = unit_cost
    pb.status = "posted"
    pb.row_version += 1

    res = ok(_mask_cost_dict(serialize_model(pb), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"prep_batch_post:{batch_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/prep-batches/{batch_id}/reverse")
async def reverse_prep_batch(
    batch_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"prep_batch_rev:{batch_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    pb = (
        await db.execute(select(PrepBatch).where(PrepBatch.id == batch_id, PrepBatch.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not pb or pb.status != "posted":
        raise AppError(409, "INVALID_STATE", "Only posted prep batches can be reversed.")
    # The raw ingredients return to the lots they came from
    for u in (await db.execute(select(UsageEvent).where(UsageEvent.batch_id == pb.id))).scalars().all():
        lot = (await db.execute(select(Lot).where(Lot.id == u.lot_id).with_for_update())).scalar_one()
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) + Decimal(str(u.quantity)))
        lot.row_version += 1
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=pb.outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                signed_qty=Decimal(str(u.quantity)),
                source_ref=f"REV:{pb.doc_no}",
                event_type="reversal",
                reversal_id=u.movement_id,
            )
        )
    if pb.output_lot_id:
        out_lot = (await db.execute(select(Lot).where(Lot.id == pb.output_lot_id).with_for_update())).scalar_one()
        if Decimal(str(out_lot.current_qty)) != Decimal(str(pb.actual_yield)):
            raise AppError(409, "BATCH_ALREADY_USED", "Part of this batch was already used; correct the rest with a stock count.")
        out_lot.current_qty = Decimal("0")
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=pb.outlet_id,
                created_by=ctx.user.id,
                lot_id=out_lot.id,
                signed_qty=-Decimal(str(pb.actual_yield)),
                source_ref=f"REV:{pb.doc_no}",
                event_type="reversal",
            )
        )
    pb.status = "reversed"
    pb.row_version += 1
    res = ok(_mask_cost_dict(serialize_model(pb), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"prep_batch_rev:{batch_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/prep-batches/{batch_id}/history")
async def prep_batch_history(
    batch_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.prep_batches:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, batch_id)


# ─── M09 Usage Events (API-REC-021..024) ───────────────────────────────────

@router.get("/usage-events")
async def list_usage_events(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ticket_item_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("rec.usage_events:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(UsageEvent), UsageEvent, ctx, outlet_id).order_by(UsageEvent.created_at.desc())
    if ticket_item_id:
        stmt = stmt.where(UsageEvent.ticket_item_id == ticket_item_id)
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _mask_cost_dict(serialize_model(r), ctx))


@router.get("/usage-events/{event_id}")
async def get_usage_event(
    event_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("rec.usage_events:V")),
    db: AsyncSession = Depends(get_db),
):
    ue = (await db.execute(select(UsageEvent).where(UsageEvent.id == event_id, UsageEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ue:
        raise AppError(404, "NOT_FOUND", "Usage event not found.")
    return ok(_mask_cost_dict(serialize_model(ue), ctx))


@router.post("/usage-events/{event_id}/post")
async def post_manual_usage_event(
    event_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rec.usage_events:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"usage_post:{event_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    lot = (await db.execute(select(Lot).where(Lot.id == uuid.UUID(str(payload["lot_id"])), Lot.tenant_id == ctx.tenant_id).with_for_update())).scalar_one_or_none()
    if not lot or not _is_usable(lot, await _trading_today(db, await _lot_outlet_id(db, lot))):
        raise AppError(409, "LOT_NOT_ELIGIBLE", "Selected lot is quarantined, expired, or missing (FR-084).")
    qty = q_qty(payload["quantity"])
    if qty <= Decimal("0") or Decimal(str(lot.current_qty)) < qty:
        raise AppError(409, "INSUFFICIENT_LOT_BALANCE", "Insufficient balance on selected lot.")
    lot.current_qty = q_qty(Decimal(str(lot.current_qty)) - qty)
    mov = Movement(
        tenant_id=ctx.tenant_id,
        outlet_id=await _lot_outlet_id(db, lot),
        created_by=ctx.user.id,
        lot_id=lot.id,
        signed_qty=-qty,
        source_ref=str(event_id),
        event_type="usage",
    )
    db.add(mov)
    await db.flush()
    ue = UsageEvent(
        id=event_id,
        tenant_id=ctx.tenant_id,
        outlet_id=mov.outlet_id,
        created_by=ctx.user.id,
        ingredient_id=lot.ingredient_id,
        lot_id=lot.id,
        quantity=qty,
        unit_cost=lot.unit_cost,
        event_key=str(payload.get("event_key") or f"manual:{event_id}"),
        movement_id=mov.id,
    )
    db.add(ue)
    await db.flush()
    res = ok(_mask_cost_dict(serialize_model(ue), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"usage_post:{event_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/usage-events/{event_id}/reverse")
async def reverse_usage_event(
    event_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("rec.usage_events:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-REC-024 / FR-080, FR-086 / AC-080: Reverse authorized unconsumed duplicate issue via linked positive movement."""
    cached = await check_idempotency(db, ctx.tenant_id, f"usage_rev:{event_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    ue = (await db.execute(select(UsageEvent).where(UsageEvent.id == event_id, UsageEvent.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ue:
        raise AppError(404, "NOT_FOUND", "Usage event not found.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Reversal reason is mandatory (FR-080).")
    if ue.ticket_item_id is not None or ue.batch_id is not None:
        raise AppError(
            409, "INGREDIENTS_CONSUMED", "Ingredients used in a preparation stay used; only a mistaken manual issue can be reversed (FR-080)."
        )

    already_rev = (await db.execute(select(Movement).where(Movement.reversal_id == ue.movement_id))).scalar_one_or_none()
    if already_rev:
        raise AppError(409, "ALREADY_REVERSED", "Usage issue has already been reversed.")

    lot = (await db.execute(select(Lot).where(Lot.id == ue.lot_id).with_for_update())).scalar_one()
    lot.current_qty = q_qty(Decimal(str(lot.current_qty)) + Decimal(str(ue.quantity)))
    rev_mov = Movement(
        tenant_id=ctx.tenant_id,
        outlet_id=ue.outlet_id,
        created_by=ctx.user.id,
        lot_id=lot.id,
        signed_qty=Decimal(str(ue.quantity)),
        source_ref=f"REV:{ue.id}",
        event_type="reversal",
        reversal_id=ue.movement_id,
    )
    db.add(rev_mov)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "USAGE_ISSUE_REVERSED", str(ue.id), {"reason": reason, "restored_qty": str(ue.quantity)}, outlet_id=ue.outlet_id)
    res = ok({"usage_event": _mask_cost_dict(serialize_model(ue), ctx), "compensating_movement": serialize_model(rev_mov)})
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"usage_rev:{event_id}", idempotency_key, payload, res)
    await db.commit()
    return res


# ─── M10 Ingredients (API-INV-001..006) ────────────────────────────────────

@router.get("/ingredients")
async def list_ingredients(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    low_stock_only: bool = False,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:V")),
    db: AsyncSession = Depends(get_db),
):
    """FR-081, FR-082 / AC-082: Track base unit & purchase pack, and flag available stock <= reorder_level."""
    stmt = select(Ingredient).where(Ingredient.tenant_id == ctx.tenant_id).order_by(Ingredient.sku.asc())
    if q:
        stmt = stmt.where((Ingredient.sku.ilike(f"%{q}%")) | (Ingredient.name.ilike(f"%{q}%")) | (Ingredient.barcode.ilike(f"%{q}%")))
    # The low-stock filter depends on balances, so it is applied to every ingredient before paging.
    res = await paginate_query(db, stmt, 1 if low_stock_only else page, 200 if low_stock_only else page_size)

    # Enrich with outlet available stock & reorder alert flag
    oid = ctx.active_outlet_id
    loc_stmt = select(Location).where(Location.tenant_id == ctx.tenant_id, Location.location_type.in_(["store", "prep"]))
    if oid:
        loc_stmt = loc_stmt.where(Location.outlet_id == oid)
    locs = (await db.execute(loc_stmt)).scalars().all()
    loc_ids = [l.id for l in locs]
    today = await _trading_today(db, oid) if oid else compute_trading_date()
    lots = (
        await db.execute(
            select(Lot).where(
                Lot.tenant_id == ctx.tenant_id,
                Lot.location_id.in_(loc_ids) if loc_ids else False,
                Lot.state_code == "eligible",
            )
        )
    ).scalars().all() if loc_ids else []

    avail_by_ing: dict[str, Decimal] = {}
    for l in lots:
        if not _is_usable(l, today):
            continue
        k = str(l.ingredient_id)
        avail_by_ing[k] = avail_by_ing.get(k, Decimal("0")) + Decimal(str(l.current_qty))

    enriched = []
    for item in res["items"]:
        _mask_cost_dict(item, ctx)
        av = avail_by_ing.get(item["id"], Decimal("0"))
        rl = Decimal(str(item["reorder_level"]))
        item["available_qty"] = float(av)
        item["needs_reorder"] = av <= rl
        if not low_stock_only or item["needs_reorder"]:
            enriched.append(item)

    if low_stock_only:
        res = page_response(enriched[(page - 1) * page_size : page * page_size], total=len(enriched), page=page, page_size=page_size)
    else:
        res["items"] = enriched
        res["data"] = enriched
    return res


@router.post("/ingredients", status_code=201)
async def create_ingredient(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:C")),
    db: AsyncSession = Depends(get_db),
):
    sku = str(payload["sku"]).strip().upper()
    dup = (await db.execute(select(Ingredient).where(Ingredient.tenant_id == ctx.tenant_id, Ingredient.sku == sku))).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_SKU", f"Ingredient '{sku}' already exists.")
    if q_qty(payload.get("purchase_pack", 1)) <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Purchase pack size must be more than zero.")
    ing = Ingredient(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        sku=sku,
        name=str(payload["name"]),
        name_km=str(payload.get("name_km") or payload["name"]),
        base_unit=str(payload.get("base_unit") or "g"),
        purchase_unit=str(payload.get("purchase_unit") or "pack"),
        reorder_level=q_qty(payload.get("reorder_level", 0)),
        average_cost=Decimal(str(payload.get("average_cost", "0"))),
        purchase_pack=q_qty(payload.get("purchase_pack", 1)),
        barcode=payload.get("barcode"),
        active=bool(payload.get("active", True)),
    )
    db.add(ing)
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(ing), ctx))


@router.get("/ingredients/{ing_id}")
async def get_ingredient(
    ing_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:V")),
    db: AsyncSession = Depends(get_db),
):
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id, Ingredient.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ing:
        raise AppError(404, "NOT_FOUND", "Ingredient not found.")
    here = select(Location.id).where(Location.outlet_id == ctx.active_outlet_id)
    lots = (await db.execute(select(Lot).where(Lot.ingredient_id == ing.id, Lot.location_id.in_(here)).order_by(Lot.expiry.asc()))).scalars().all()
    shelf = set((await db.execute(here.where(Location.location_type.in_(["store", "prep"])))).scalars())
    today = await _trading_today(db, ctx.active_outlet_id) if ctx.active_outlet_id else compute_trading_date()
    avail = sum((Decimal(str(l.current_qty)) for l in lots if l.location_id in shelf and _is_usable(l, today)), Decimal("0"))
    d = _mask_cost_dict(serialize_model(ing), ctx)
    d["available_qty"] = float(avail)
    d["needs_reorder"] = avail <= Decimal(str(ing.reorder_level))
    d["lots"] = [_mask_cost_dict(serialize_model(l), ctx) for l in lots]
    return ok(d)


@router.patch("/ingredients/{ing_id}")
async def update_ingredient(
    ing_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:U")),
    db: AsyncSession = Depends(get_db),
):
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id, Ingredient.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ing:
        raise AppError(404, "NOT_FOUND", "Ingredient not found.")
    check_row_version(ing, payload)
    if payload.get("base_unit") and payload["base_unit"] != ing.base_unit:
        used = (
            (await db.execute(select(Lot.id).where(Lot.ingredient_id == ing.id).limit(1).execution_options(all_outlets=True))).first()
            or (await db.execute(select(Component.id).where(Component.ingredient_id == ing.id).limit(1))).first()
        )
        if used:
            raise AppError(409, "BASE_UNIT_IN_USE", "Stock and recipes already use this unit; create a new ingredient instead (FR-081).")
    if payload.get("purchase_pack") is not None and q_qty(payload["purchase_pack"]) <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Purchase pack size must be more than zero.")
    for f in ("name", "name_km", "base_unit", "purchase_unit", "barcode", "active"):
        if f in payload and payload[f] is not None:
            setattr(ing, f, payload[f])
    if "reorder_level" in payload and payload["reorder_level"] is not None:
        ing.reorder_level = q_qty(payload["reorder_level"])
    if "purchase_pack" in payload and payload["purchase_pack"] is not None:
        ing.purchase_pack = q_qty(payload["purchase_pack"])
    if "average_cost" in payload and payload["average_cost"] is not None:
        ing.average_cost = Decimal(str(payload["average_cost"]))
    ing.row_version += 1
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(ing), ctx))


@router.post("/ingredients/{ing_id}/activate")
async def activate_ingredient(
    ing_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:M")),
    db: AsyncSession = Depends(get_db),
):
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id, Ingredient.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not ing:
        raise AppError(404, "NOT_FOUND", "Ingredient not found.")
    ing.active = True
    ing.row_version += 1
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(ing), ctx))


@router.get("/ingredients/{ing_id}/history")
async def ingredient_history(
    ing_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.ingredients:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, ing_id)


# ─── M10 Locations (API-INV-017..022) ──────────────────────────────────────

@router.get("/locations")
async def list_locations(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    location_type: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Location), Location, ctx, outlet_id).order_by(Location.location_code.asc())
    if location_type:
        stmt = stmt.where(Location.location_type == location_type)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/locations", status_code=201)
async def create_location(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = target_outlet_id(ctx, payload)
    if str(payload.get("location_type") or "store") not in {"store", "prep", "quarantine", "transit"}:
        raise AppError(422, "INVALID_LOCATION_TYPE", "Location type is store, prep, quarantine or transit (FR-087).")
    lcode = str(payload["location_code"]).strip().upper()
    loc = Location(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        location_code=lcode,
        name=str(payload.get("name") or lcode),
        location_type=str(payload.get("location_type") or "store"),
        active=bool(payload.get("active", True)),
    )
    db.add(loc)
    await db.commit()
    return ok(serialize_model(loc))


@router.get("/locations/{loc_id}")
async def get_location(
    loc_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:V")),
    db: AsyncSession = Depends(get_db),
):
    loc = (await db.execute(select(Location).where(Location.id == loc_id, Location.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not loc:
        raise AppError(404, "NOT_FOUND", "Location not found.")
    bal = (await db.execute(select(func.coalesce(func.sum(Lot.current_qty), 0)).where(Lot.location_id == loc.id))).scalar_one()
    d = serialize_model(loc)
    d["total_balance"] = float(bal)
    return ok(d)


@router.patch("/locations/{loc_id}")
async def update_location(
    loc_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:U")),
    db: AsyncSession = Depends(get_db),
):
    """FR-088 / AC-088: Prevent retiring a location while any ingredient balance remains (> 0)."""
    loc = (await db.execute(select(Location).where(Location.id == loc_id, Location.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not loc:
        raise AppError(404, "NOT_FOUND", "Location not found.")
    check_row_version(loc, payload)
    if payload.get("active") is False:
        bal = (await db.execute(select(func.coalesce(func.sum(Lot.current_qty), 0)).where(Lot.location_id == loc.id))).scalar_one()
        if Decimal(str(bal)) > Decimal("0"):
            raise AppError(
                409,
                "LOCATION_HAS_BALANCE",
                f"Cannot retire location '{loc.location_code}' while {bal} units remain on hand (FR-088 / AC-088).",
            )
    for f in ("name", "location_type", "active"):
        if f in payload and payload[f] is not None:
            setattr(loc, f, payload[f])
    loc.row_version += 1
    await db.commit()
    return ok(serialize_model(loc))


@router.post("/locations/{loc_id}/activate")
async def activate_location(
    loc_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:M")),
    db: AsyncSession = Depends(get_db),
):
    loc = (await db.execute(select(Location).where(Location.id == loc_id, Location.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not loc:
        raise AppError(404, "NOT_FOUND", "Location not found.")
    if payload.get("active") is False:
        return await update_location(loc_id, {"active": False, "row_version": loc.row_version}, ctx, db)
    loc.active = True
    loc.row_version += 1
    await db.commit()
    return ok(serialize_model(loc))


@router.get("/locations/{loc_id}/history")
async def location_history(
    loc_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.locations:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, loc_id)


# ─── M10 Lots & Movements (API-INV-007..016) ───────────────────────────────

@router.get("/lots")
async def list_lots(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    ingredient_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    state_code: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Lot).where(Lot.tenant_id == ctx.tenant_id).order_by(Lot.expiry.asc(), Lot.received_at.asc())
    if ingredient_id:
        stmt = stmt.where(Lot.ingredient_id == ingredient_id)
    if location_id:
        stmt = stmt.where(Lot.location_id == location_id)
    if state_code:
        stmt = stmt.where(Lot.state_code == state_code)
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _mask_cost_dict(serialize_model(r), ctx))


@router.post("/lots", status_code=201)
async def create_lot(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:C")),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    qty = q_qty(payload.get("current_qty", payload.get("quantity", 0)))
    if qty < Decimal("0") or Decimal(str(payload.get("unit_cost") or 0)) < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Quantity and cost cannot be negative.")
    location = (await db.execute(select(Location).where(Location.id == uuid.UUID(str(payload["location_id"]))))).scalar_one_or_none()
    if not location or not location.active or location.outlet_id not in ctx.scope_outlet_ids:
        raise AppError(404, "LOCATION_NOT_FOUND", "Active stock location not found.")
    if not (await db.execute(select(Ingredient.id).where(Ingredient.id == uuid.UUID(str(payload["ingredient_id"]))))).first():
        raise AppError(404, "INGREDIENT_NOT_FOUND", "Ingredient not found.")
    lot = Lot(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        ingredient_id=uuid.UUID(str(payload["ingredient_id"])),
        location_id=uuid.UUID(str(payload["location_id"])),
        lot_code=str(payload["lot_code"]).strip().upper(),
        expiry=date.fromisoformat(str(payload["expiry"])) if payload.get("expiry") else None,
        received_at=now,
        state_code=str(payload.get("state_code") or "eligible"),
        unit_cost=Decimal(str(payload.get("unit_cost", "0"))),
        eligible_from=now,
        current_qty=qty,
    )
    db.add(lot)
    await db.flush()
    if qty > Decimal("0"):
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=location.outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                signed_qty=qty,
                source_ref=f"LOT:{lot.lot_code}",
                event_type="receipt",
                occurred_at=now,
            )
        )
        await db.flush()
        await _refresh_average_cost(db, lot.ingredient_id)
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(lot), ctx))


@router.get("/lots/{lot_id}")
async def get_lot(
    lot_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:V")),
    db: AsyncSession = Depends(get_db),
):
    lot = (await db.execute(select(Lot).where(Lot.id == lot_id, Lot.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lot:
        raise AppError(404, "NOT_FOUND", "Lot not found.")
    return ok(_mask_cost_dict(serialize_model(lot), ctx))


@router.patch("/lots/{lot_id}")
async def update_lot(
    lot_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:U")),
    db: AsyncSession = Depends(get_db),
):
    lot = (await db.execute(select(Lot).where(Lot.id == lot_id, Lot.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lot:
        raise AppError(404, "NOT_FOUND", "Lot not found.")
    check_row_version(lot, payload)
    if "expiry" in payload:
        lot.expiry = date.fromisoformat(str(payload["expiry"])) if payload["expiry"] else None
    if "state_code" in payload and payload["state_code"]:
        if str(payload["state_code"]) not in {"eligible", "quarantined"}:
            raise AppError(422, "INVALID_LOT_STATE", "A lot is eligible or quarantined.")
        lot.state_code = str(payload["state_code"])
    lot.row_version += 1
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(lot), ctx))


@router.post("/lots/{lot_id}/receive")
async def receive_into_lot(
    lot_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"lot_receive:{lot_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    lot = (await db.execute(select(Lot).where(Lot.id == lot_id, Lot.tenant_id == ctx.tenant_id).with_for_update())).scalar_one_or_none()
    if not lot:
        raise AppError(404, "NOT_FOUND", "Lot not found.")
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == lot.ingredient_id))).scalar_one()
    packs = Decimal(str(payload.get("packs", 0)))
    base_qty = q_qty(packs * Decimal(str(ing.purchase_pack))) if packs > 0 else q_qty(payload.get("quantity", 0))
    if base_qty <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Receipt quantity must be positive.")
    if lot.state_code != "eligible":
        raise AppError(409, "LOT_NOT_ELIGIBLE", "A quarantined lot cannot receive more stock.")

    lot.current_qty = q_qty(Decimal(str(lot.current_qty)) + base_qty)
    lot.row_version += 1
    mov = Movement(
        tenant_id=ctx.tenant_id,
        outlet_id=await _lot_outlet_id(db, lot),
        created_by=ctx.user.id,
        lot_id=lot.id,
        signed_qty=base_qty,
        source_ref=str(payload.get("source_ref") or f"RCV:{lot.lot_code}"),
        event_type="receipt",
    )
    db.add(mov)
    await db.flush()
    res = ok(_mask_cost_dict(serialize_model(lot), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"lot_receive:{lot_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/lots/{lot_id}/quarantine")
async def quarantine_lot(
    lot_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-INV-012 / FR-084 / AC-084: Exclude quarantined lot from allocation."""
    lot = (await db.execute(select(Lot).where(Lot.id == lot_id, Lot.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not lot:
        raise AppError(404, "NOT_FOUND", "Lot not found.")
    lot.state_code = "quarantined"
    lot.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "LOT_QUARANTINED", str(lot.id), {"reason": payload.get("reason", "Quarantined")})
    await db.commit()
    return ok(_mask_cost_dict(serialize_model(lot), ctx))


@router.get("/lots/{lot_id}/history")
async def lot_history(
    lot_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.lots:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, lot_id)


@router.get("/movements")
async def list_movements(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    lot_id: uuid.UUID | None = None,
    event_type: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("inv.movements:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Movement), Movement, ctx, outlet_id).order_by(Movement.occurred_at.desc())
    if lot_id:
        stmt = stmt.where(Movement.lot_id == lot_id)
    if event_type:
        stmt = stmt.where(Movement.event_type == event_type)
    return await paginate_query(db, stmt, page, page_size)


@router.get("/movements/{mov_id}")
async def get_movement(
    mov_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("inv.movements:V")),
    db: AsyncSession = Depends(get_db),
):
    m = (await db.execute(select(Movement).where(Movement.id == mov_id, Movement.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not m:
        raise AppError(404, "NOT_FOUND", "Movement not found.")
    return ok(serialize_model(m))


@router.post("/movements/{mov_id}/reverse")
async def reverse_movement(
    mov_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("inv.movements:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-INV-016 / FR-086 / AC-086 / SEC-14: Preserve original movement and append linked compensating movement."""
    cached = await check_idempotency(db, ctx.tenant_id, f"mov_rev:{mov_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    orig = (await db.execute(select(Movement).where(Movement.id == mov_id, Movement.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not orig:
        raise AppError(404, "NOT_FOUND", "Movement not found.")
    already = (await db.execute(select(Movement).where(Movement.reversal_id == orig.id))).scalar_one_or_none()
    if already:
        raise AppError(409, "ALREADY_REVERSED", "Movement was already reversed.")
    if orig.event_type not in {"receipt", "usage"} or orig.reversal_id is not None:
        raise AppError(409, "NOT_REVERSIBLE", "Correct this entry through its own document: batch, transfer, waste or count.")
    used = (
        await db.execute(select(UsageEvent).where(UsageEvent.movement_id == orig.id))
    ).scalar_one_or_none()
    if used and (used.ticket_item_id is not None or used.batch_id is not None):
        raise AppError(409, "INGREDIENTS_CONSUMED", "Ingredients used in a preparation stay used (FR-070, FR-080).")
    if (await db.execute(select(GoodsReceipt.id).where(GoodsReceipt.supplier_ref == orig.source_ref, GoodsReceipt.status == "posted"))).first():
        raise AppError(409, "NOT_REVERSIBLE", "Reverse the goods receipt itself, so the order and accounts stay correct.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Give the reason for the correction (FR-086).")

    lot = (await db.execute(select(Lot).where(Lot.id == orig.lot_id).with_for_update())).scalar_one()
    comp_qty = -Decimal(str(orig.signed_qty))
    if Decimal(str(lot.current_qty)) + comp_qty < Decimal("0"):
        raise AppError(409, "NEGATIVE_STOCK_BLOCKED", "Reversing this receipt would drive lot balance negative.")

    lot.current_qty = q_qty(Decimal(str(lot.current_qty)) + comp_qty)
    lot.row_version += 1
    comp = Movement(
        tenant_id=ctx.tenant_id,
        outlet_id=orig.outlet_id,
        created_by=ctx.user.id,
        lot_id=lot.id,
        signed_qty=comp_qty,
        source_ref=f"REV:{orig.source_ref}",
        event_type="reversal",
        reversal_id=orig.id,
    )
    db.add(comp)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MOVEMENT_REVERSED", str(orig.id), {"reason": reason, "reversal_id": str(comp.id)}, outlet_id=orig.outlet_id)
    res = ok({"original": serialize_model(orig), "reversal": serialize_model(comp), "lot_balance": float(lot.current_qty)})
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"mov_rev:{mov_id}", idempotency_key, payload, res)
    await db.commit()
    return res


# ─── M11 Suppliers, Purchase Orders, Goods Receipts & Transfers ────────────

@router.get("/suppliers")
async def list_suppliers(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    approved: bool | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Supplier).where(Supplier.tenant_id == ctx.tenant_id).order_by(Supplier.supplier_code.asc())
    if approved is not None:
        stmt = stmt.where(Supplier.approved.is_(approved))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/suppliers", status_code=201)
async def create_supplier(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:C")),
    db: AsyncSession = Depends(get_db),
):
    scode = str(payload["supplier_code"]).strip().upper()
    dup = (await db.execute(select(Supplier).where(Supplier.tenant_id == ctx.tenant_id, Supplier.supplier_code == scode))).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_SUPPLIER", f"Supplier '{scode}' already exists.")
    sup = Supplier(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        supplier_code=scode,
        name=str(payload["name"]),
        contact_phone=str(payload.get("contact_phone") or ""),
        currency=str(payload.get("currency") or "USD"),
        # New suppliers wait for the approve step (FR-089).
        approved=False,
        suspended=False,
    )
    db.add(sup)
    await db.commit()
    return ok(serialize_model(sup))


@router.get("/suppliers/{sup_id}")
async def get_supplier(
    sup_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:V")),
    db: AsyncSession = Depends(get_db),
):
    sup = (await db.execute(select(Supplier).where(Supplier.id == sup_id, Supplier.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sup:
        raise AppError(404, "NOT_FOUND", "Supplier not found.")
    return ok(serialize_model(sup))


@router.patch("/suppliers/{sup_id}")
async def update_supplier(
    sup_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:U")),
    db: AsyncSession = Depends(get_db),
):
    sup = (await db.execute(select(Supplier).where(Supplier.id == sup_id, Supplier.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sup:
        raise AppError(404, "NOT_FOUND", "Supplier not found.")
    check_row_version(sup, payload)
    for f in ("name", "contact_phone", "currency"):
        if f in payload and payload[f] is not None:
            setattr(sup, f, payload[f])
    sup.row_version += 1
    await db.commit()
    return ok(serialize_model(sup))


@router.post("/suppliers/{sup_id}/approve")
async def approve_supplier(
    sup_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:A")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"sup_approve:{sup_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    sup = (await db.execute(select(Supplier).where(Supplier.id == sup_id, Supplier.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sup:
        raise AppError(404, "NOT_FOUND", "Supplier not found.")
    sup.approved = True
    sup.suspended = False
    sup.row_version += 1
    res = ok(serialize_model(sup))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"sup_approve:{sup_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/suppliers/{sup_id}/suspend")
async def suspend_supplier(
    sup_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-089, FR-090 / AC-089, AC-090: Suspend supplier from new POs while keeping historic delivery references."""
    sup = (await db.execute(select(Supplier).where(Supplier.id == sup_id, Supplier.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sup:
        raise AppError(404, "NOT_FOUND", "Supplier not found.")
    sup.approved = False
    sup.suspended = True
    sup.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "SUPPLIER_SUSPENDED", str(sup.id), serialize_model(sup))
    await db.commit()
    return ok(serialize_model(sup))


@router.get("/suppliers/{sup_id}/history")
async def supplier_history(
    sup_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.suppliers:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, sup_id)


@router.get("/purchase-orders")
async def list_purchase_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(PurchaseOrder), PurchaseOrder, ctx, outlet_id).order_by(PurchaseOrder.created_at.desc())
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    return await paginate_query(db, stmt, page, page_size)


async def _purchase_lines(db: AsyncSession, lines: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Decimal]:
    """Check the ordered lines and compute the total; one line per ingredient so receipts can be matched (FR-092)."""
    result: list[dict[str, Any]] = []
    total = Decimal("0.00")
    seen: set[str] = set()
    for line in lines:
        ingredient_id = str(uuid.UUID(str(line["ingredient_id"])))
        packs = Decimal(str(line.get("packs_ordered", line.get("quantity", 1))))
        price = Decimal(str(line.get("unit_price", 0)))
        if packs <= Decimal("0") or price < Decimal("0"):
            raise AppError(422, "INVALID_ORDER_LINE", "Packs must be more than zero and the price cannot be negative.")
        if ingredient_id in seen:
            raise AppError(422, "DUPLICATE_ORDER_LINE", "Each ingredient can appear once per purchase order.")
        if not (await db.execute(select(Ingredient.id).where(Ingredient.id == uuid.UUID(ingredient_id)))).first():
            raise AppError(422, "INGREDIENT_NOT_FOUND", "A line refers to an unknown ingredient.")
        seen.add(ingredient_id)
        total += q_money(packs * price)
        result.append(
            {
                "ingredient_id": ingredient_id,
                "packs_ordered": float(packs),
                "packs_received": 0.0,
                "packs_outstanding": float(packs),
                "unit_price": float(price),
            }
        )
    return result, total


@router.post("/purchase-orders", status_code=201)
async def create_purchase_order(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-089 / BR-PUR-01 / TS-041: Require an approved non-suspended supplier for new purchase commitments."""
    sup_id = uuid.UUID(str(payload["supplier_id"]))
    sup = (await db.execute(select(Supplier).where(Supplier.id == sup_id, Supplier.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not sup or not sup.approved or sup.suspended:
        raise AppError(409, "SUPPLIER_NOT_APPROVED", "New purchase orders require an active approved supplier (FR-089 / AC-089).")

    oid = target_outlet_id(ctx, payload)
    outlet = (await db.execute(select(Outlet).where(Outlet.id == oid))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "PO")
    normalized_lines, tot = await _purchase_lines(db, payload.get("ordered_lines") or [])

    po = PurchaseOrder(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="draft",
        supplier_id=sup.id,
        outlet_id=outlet.id,
        expected_at=datetime.now(timezone.utc),
        ordered_lines=normalized_lines,
        currency=str(payload.get("currency") or sup.currency),
        total_amount=tot,
    )
    db.add(po)
    await db.commit()
    return ok(serialize_model(po))


@router.get("/purchase-orders/{po_id}")
async def get_purchase_order(
    po_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po:
        raise AppError(404, "NOT_FOUND", "Purchase order not found.")
    sup = (await db.execute(select(Supplier).where(Supplier.id == po.supplier_id))).scalar_one_or_none()
    d = serialize_model(po)
    d["supplier_name"] = sup.name if sup else None
    return ok(d)


@router.patch("/purchase-orders/{po_id}")
async def update_purchase_order(
    po_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:U")),
    db: AsyncSession = Depends(get_db),
):
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po or po.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft purchase orders can be updated.")
    check_row_version(po, payload)
    if "ordered_lines" in payload and payload["ordered_lines"] is not None:
        po.ordered_lines, po.total_amount = await _purchase_lines(db, payload["ordered_lines"])
    po.row_version += 1
    await db.commit()
    return ok(serialize_model(po))


@router.post("/purchase-orders/{po_id}/submit")
async def submit_purchase_order(
    po_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"po_submit:{po_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po or po.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft purchase orders can be submitted.")
    if not po.ordered_lines:
        raise AppError(422, "ORDER_LINES_REQUIRED", "Add at least one ingredient to the purchase order.")
    po.status = "submitted"
    po.row_version += 1
    res = ok(serialize_model(po))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"po_submit:{po_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/purchase-orders/{po_id}/approve")
async def approve_purchase_order(
    po_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:A")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"po_approve:{po_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po or po.status != "submitted":
        raise AppError(409, "INVALID_STATE", "Submit the purchase order before approving it.")
    if po.created_by == ctx.user.id:
        raise AppError(409, "SEPARATION_OF_DUTIES", "Someone other than the buyer who wrote the order must approve it (SEC-05).")
    supplier = (await db.execute(select(Supplier).where(Supplier.id == po.supplier_id))).scalar_one()
    if not supplier.approved or supplier.suspended:
        raise AppError(409, "SUPPLIER_NOT_APPROVED", "The supplier is no longer approved (FR-089 / AC-089).")
    po.status = "approved"
    po.approved_by = ctx.user.id
    po.row_version += 1
    res = ok(serialize_model(po))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"po_approve:{po_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/purchase-orders/{po_id}/close")
async def close_purchase_order(
    po_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"po_close:{po_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po:
        raise AppError(404, "NOT_FOUND", "Purchase order not found.")
    if po.status not in {"approved", "received"}:
        raise AppError(409, "INVALID_STATE", "Only an approved or received purchase order can be closed.")
    po.status = "closed"
    po.row_version += 1
    res = ok(serialize_model(po))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"po_close:{po_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/purchase-orders/{po_id}/history")
async def purchase_order_history(
    po_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.purchase_orders:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, po_id)


# ─── M11 Goods Receipts (API-PUR-016..022) ─────────────────────────────────

@router.get("/goods-receipts")
async def list_goods_receipts(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    purchase_id: uuid.UUID | None = None,
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(GoodsReceipt), GoodsReceipt, ctx, outlet_id).order_by(GoodsReceipt.created_at.desc())
    if purchase_id:
        stmt = stmt.where(GoodsReceipt.purchase_id == purchase_id)
    res = await paginate_query(db, stmt, page, page_size)
    # FR-090: Retain historic supplier name even if supplier was subsequently suspended!
    pids = {uuid.UUID(i["purchase_id"]) for i in res["items"]}
    if pids:
        pos = {p.id: p for p in (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id.in_(pids)))).scalars().all()}
        sids = {p.supplier_id for p in pos.values()}
        sups = {s.id: s for s in (await db.execute(select(Supplier).where(Supplier.id.in_(sids)))).scalars().all()}
        for item in res["items"]:
            po_obj = pos.get(uuid.UUID(item["purchase_id"]))
            sup_obj = sups.get(po_obj.supplier_id) if po_obj else None
            item["supplier_name"] = sup_obj.name if sup_obj else None
    return res


def _check_accepted_lines(po: PurchaseOrder, lines: list[dict[str, Any]]) -> None:
    """FR-091, FR-092: only ordered ingredients, and never more packs than are still outstanding."""
    outstanding = {str(line["ingredient_id"]): Decimal(str(line.get("packs_outstanding", 0))) for line in po.ordered_lines or []}
    for line in lines:
        key = str(line["ingredient_id"])
        packs = Decimal(str(line.get("packs_accepted", line.get("quantity", 0))))
        if packs < Decimal("0"):
            raise AppError(422, "INVALID_QUANTITY", "Accepted packs cannot be negative.")
        if key not in outstanding:
            raise AppError(409, "NOT_ORDERED", "A delivered ingredient is not on this purchase order (FR-091).")
        if packs > outstanding[key]:
            raise AppError(409, "OVER_RECEIPT", f"Only {outstanding[key].normalize():f} packs are still outstanding (FR-092).")
        outstanding[key] -= packs


@router.post("/goods-receipts", status_code=201)
async def create_goods_receipt(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:C")),
    db: AsyncSession = Depends(get_db),
):
    """FR-091, FR-094: Require approved PO before receiving and deduplicate supplier_ref within merchant."""
    pid = uuid.UUID(str(payload["purchase_id"]))
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == pid, PurchaseOrder.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not po:
        raise AppError(404, "PO_NOT_FOUND", "Purchase order not found.")
    if po.status not in {"approved", "received"}:
        raise AppError(409, "PO_NOT_APPROVED", "Unapproved purchase order cannot receive stock (FR-091 / AC-091 / TS-042).")

    sref = str(payload["supplier_ref"]).strip()
    dup = (
        await db.execute(select(GoodsReceipt).where(GoodsReceipt.tenant_id == ctx.tenant_id, GoodsReceipt.supplier_ref == sref))
    ).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_DELIVERY_REF", f"Supplier delivery reference '{sref}' was already recorded (FR-094 / AC-094).")

    outlet = (await db.execute(select(Outlet).where(Outlet.id == po.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "GRN")
    loc_id = uuid.UUID(str(payload["location_id"])) if payload.get("location_id") else None
    if loc_id:
        await _require_stock_location(db, loc_id, po.outlet_id)
    _check_accepted_lines(po, payload.get("accepted_lines") or [])

    grn = GoodsReceipt(
        tenant_id=ctx.tenant_id,
        outlet_id=po.outlet_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="draft",
        purchase_id=po.id,
        location_id=loc_id,
        supplier_ref=sref,
        accepted_lines=payload.get("accepted_lines") or [],
        total=q_money(payload.get("total", 0)),
    )
    db.add(grn)
    await db.commit()
    return ok(serialize_model(grn))


@router.get("/goods-receipts/{grn_id}")
async def get_goods_receipt(
    grn_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    grn = (await db.execute(select(GoodsReceipt).where(GoodsReceipt.id == grn_id, GoodsReceipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not grn:
        raise AppError(404, "NOT_FOUND", "Goods receipt not found.")
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == grn.purchase_id))).scalar_one()
    sup = (await db.execute(select(Supplier).where(Supplier.id == po.supplier_id))).scalar_one()
    d = serialize_model(grn)
    d["supplier_name"] = sup.name
    d["supplier_code"] = sup.supplier_code
    return ok(d)


@router.patch("/goods-receipts/{grn_id}")
async def update_goods_receipt(
    grn_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:U")),
    db: AsyncSession = Depends(get_db),
):
    grn = (await db.execute(select(GoodsReceipt).where(GoodsReceipt.id == grn_id, GoodsReceipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not grn or grn.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft goods receipts can be updated.")
    check_row_version(grn, payload)
    if "accepted_lines" in payload and payload["accepted_lines"] is not None:
        po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == grn.purchase_id))).scalar_one()
        _check_accepted_lines(po, payload["accepted_lines"])
        grn.accepted_lines = payload["accepted_lines"]
    grn.row_version += 1
    await db.commit()
    return ok(serialize_model(grn))


@router.post("/goods-receipts/{grn_id}/post")
async def post_goods_receipt(
    grn_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PUR-020 / FR-081, FR-091..FR-093, TS-037, TS-043, EX-01:
    - Converts accepted purchase packs * ingredient.purchase_pack into base units (e.g. 2 bags * 1000g = 2000g @ $24 -> $0.012/g).
    - Tracks remaining packs_outstanding on partial receipt (10 ordered - 6 accepted = 4 outstanding FR-092!).
    - Posts balanced Inventory / Supplier Payable journal (DR 130 Inventory / CR 201 Supplier payable).
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"grn_post:{grn_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    grn = (await db.execute(select(GoodsReceipt).where(GoodsReceipt.id == grn_id, GoodsReceipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not grn:
        raise AppError(404, "NOT_FOUND", "Goods receipt not found.")
    if grn.status == "posted":
        return ok(serialize_model(grn))
    if grn.status != "draft":
        raise AppError(409, "INVALID_STATE", "A reversed goods receipt cannot be posted again.")

    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == grn.purchase_id).with_for_update())).scalar_one()
    _check_accepted_lines(po, grn.accepted_lines or [])
    if not any(Decimal(str(a.get("packs_accepted", a.get("quantity", 0)))) > 0 for a in grn.accepted_lines or []):
        raise AppError(422, "NOTHING_ACCEPTED", "Enter the accepted packs before posting.")
    if po.status not in {"approved", "received"}:
        raise AppError(409, "PO_NOT_APPROVED", "Purchase order must be approved before posting receipt (FR-091).")

    loc = (
        (await db.execute(select(Location).where(Location.id == grn.location_id))).scalar_one_or_none()
        if grn.location_id
        else (await db.execute(select(Location).where(Location.outlet_id == po.outlet_id, Location.location_type == "store"))).scalars().first()
    )
    if not loc:
        raise AppError(409, "LOCATION_NOT_FOUND", "No receiving stockroom location found for outlet.")

    po_lines_by_ing = {str(l["ingredient_id"]): dict(l) for l in (po.ordered_lines or [])}
    total_val = Decimal("0.00")
    now = datetime.now(timezone.utc)
    created_lots = []

    for idx, acc in enumerate(grn.accepted_lines or []):
        ing_id = uuid.UUID(str(acc["ingredient_id"]))
        ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id))).scalar_one()
        packs_acc = Decimal(str(acc.get("packs_accepted", acc.get("quantity", 0))))
        if packs_acc <= Decimal("0"):
            continue
        po_line = po_lines_by_ing.get(str(ing_id), {})
        # Stock is valued at the price that was approved (FR-091)
        pack_price = Decimal(str(po_line.get("unit_price", 0)))
        base_qty = q_qty(packs_acc * Decimal(str(ing.purchase_pack)))
        line_cost = q_money(packs_acc * pack_price)
        unit_base_cost = (line_cost / base_qty).quantize(Decimal("0.000001"))
        total_val += line_cost

        lot = Lot(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            ingredient_id=ing.id,
            location_id=loc.id,
            lot_code=str(acc.get("lot_code") or f"LOT-{grn.supplier_ref}-{idx + 1}"),
            expiry=date.fromisoformat(str(acc["expiry"])) if acc.get("expiry") else None,
            received_at=now,
            state_code="eligible",
            unit_cost=unit_base_cost,
            eligible_from=now,
            current_qty=base_qty,
        )
        db.add(lot)
        await db.flush()
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=po.outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                signed_qty=base_qty,
                source_ref=grn.supplier_ref,
                event_type="receipt",
                occurred_at=now,
            )
        )
        created_lots.append(lot)

        if str(ing_id) in po_lines_by_ing:
            prev_rec = Decimal(str(po_line.get("packs_received", 0))) + packs_acc
            ordered_p = Decimal(str(po_line.get("packs_ordered", prev_rec)))
            await _refresh_average_cost(db, ing.id)
            po_line["packs_received"] = float(prev_rec)
            po_line["packs_outstanding"] = float(max(Decimal("0"), ordered_p - prev_rec))
            po_lines_by_ing[str(ing_id)] = po_line

    po.ordered_lines = list(po_lines_by_ing.values())
    all_fulfilled = all(Decimal(str(l.get("packs_outstanding", 0))) <= Decimal("0") for l in po.ordered_lines)
    po.status = "received" if all_fulfilled else "approved"
    po.row_version += 1

    grn.total = total_val
    grn.status = "posted"
    grn.location_id = loc.id
    grn.row_version += 1

    outlet = (await db.execute(select(Outlet).where(Outlet.id == po.outlet_id))).scalar_one()
    bdate = compute_trading_date(now, outlet.zone, outlet.trading_cutoff)
    if total_val > Decimal("0"):
        await post_balanced_journal(
            db=db,
            tenant_id=ctx.tenant_id,
            outlet_id=po.outlet_id,
            event_ref=f"GRN:{grn.supplier_ref}",
            currency=po.currency,
            posting_date=bdate,
            lines=[
                {"account_code": "130", "debit": total_val, "credit": Decimal("0"), "description": f"Goods receipt {grn.supplier_ref}"},
                {"account_code": "201", "debit": Decimal("0"), "credit": total_val, "description": f"Supplier payable {grn.supplier_ref}"},
            ],
            created_by=ctx.user.id,
        )

    d = serialize_model(grn)
    d["purchase_order"] = serialize_model(po)
    d["created_lots"] = [serialize_model(l) for l in created_lots]
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"grn_post:{grn_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/goods-receipts/{grn_id}/reverse")
async def reverse_goods_receipt(
    grn_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"grn_rev:{grn_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    grn = (await db.execute(select(GoodsReceipt).where(GoodsReceipt.id == grn_id, GoodsReceipt.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not grn or grn.status != "posted":
        raise AppError(409, "INVALID_STATE", "Only posted goods receipts can be reversed.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Give the reason for reversing this receipt.")
    movs = (await db.execute(select(Movement).where(Movement.tenant_id == ctx.tenant_id, Movement.source_ref == grn.supplier_ref, Movement.event_type == "receipt"))).scalars().all()
    for m in movs:
        lot = (await db.execute(select(Lot).where(Lot.id == m.lot_id).with_for_update())).scalar_one()
        if Decimal(str(lot.current_qty)) < Decimal(str(m.signed_qty)):
            raise AppError(409, "STOCK_ALREADY_USED", f"Part of lot {lot.lot_code} was already used; correct it with a stock count.")
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) - Decimal(str(m.signed_qty)))
        lot.row_version += 1
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=grn.outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                signed_qty=-Decimal(str(m.signed_qty)),
                source_ref=f"REV:{grn.supplier_ref}",
                event_type="reversal",
                reversal_id=m.id,
            )
        )
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == grn.purchase_id).with_for_update())).scalar_one()
    returned = {str(a["ingredient_id"]): Decimal("0") for a in grn.accepted_lines or []}
    for a in grn.accepted_lines or []:
        returned[str(a["ingredient_id"])] += Decimal(str(a.get("packs_accepted", a.get("quantity", 0))))
    new_lines = []
    for line in po.ordered_lines or []:
        back = returned.get(str(line["ingredient_id"]), Decimal("0"))
        received = max(Decimal("0"), Decimal(str(line.get("packs_received", 0))) - back)
        ordered = Decimal(str(line.get("packs_ordered", 0)))
        new_lines.append({**line, "packs_received": float(received), "packs_outstanding": float(max(Decimal("0"), ordered - received))})
    po.ordered_lines = new_lines
    if po.status == "received":
        po.status = "approved"
    po.row_version += 1
    if Decimal(str(grn.total)) > Decimal("0"):
        await post_balanced_journal(
            db=db,
            tenant_id=ctx.tenant_id,
            outlet_id=grn.outlet_id,
            event_ref=f"GRN-REV:{grn.supplier_ref}",
            currency=po.currency,
            posting_date=await _trading_today(db, grn.outlet_id),
            lines=[
                {"account_code": "201", "debit": q_money(grn.total), "credit": Decimal("0"), "description": f"Reversed receipt {grn.supplier_ref}"},
                {"account_code": "130", "debit": Decimal("0"), "credit": q_money(grn.total), "description": f"Reversed receipt {grn.supplier_ref}"},
            ],
            created_by=ctx.user.id,
        )
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "GOODS_RECEIPT_REVERSED", str(grn.id), {"reason": reason, "total": str(grn.total)}, outlet_id=grn.outlet_id
    )
    grn.status = "reversed"
    grn.row_version += 1
    res = ok(serialize_model(grn))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"grn_rev:{grn_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/goods-receipts/{grn_id}/history")
async def goods_receipt_history(
    grn_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.goods_receipts:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, grn_id)


# ─── M11 Transfers (API-PUR-023..030) ──────────────────────────────────────

@router.get("/transfers")
async def list_transfers(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    status: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Transfer).where(Transfer.tenant_id == ctx.tenant_id).order_by(Transfer.created_at.desc())
    if status:
        stmt = stmt.where(Transfer.status == status)
    return await paginate_query(db, stmt, page, page_size)


def _transfer_lines(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: dict[str, Decimal] = {}
    for line in lines:
        key = str(uuid.UUID(str(line["ingredient_id"])))
        quantity = q_qty(line["quantity"])
        if quantity <= Decimal("0"):
            raise AppError(422, "INVALID_QUANTITY", "Transfer quantities must be more than zero.")
        result[key] = result.get(key, Decimal("0")) + quantity
    return [{"ingredient_id": key, "quantity": float(quantity)} for key, quantity in result.items()]


@router.post("/transfers", status_code=201)
async def create_transfer(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:C")),
    db: AsyncSession = Depends(get_db),
):
    from_id = uuid.UUID(str(payload["from_id"]))
    to_id = uuid.UUID(str(payload["to_id"]))
    from_loc = (await db.execute(select(Location).where(Location.id == from_id, Location.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not from_loc:
        raise AppError(404, "LOCATION_NOT_FOUND", "Origin location not found.")
    to_loc = (
        await db.execute(select(Location).where(Location.id == to_id, Location.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not to_loc:
        raise AppError(404, "LOCATION_NOT_FOUND", "Destination location not found.")
    if from_loc.id == to_loc.id:
        raise AppError(422, "SAME_LOCATION", "Origin and destination must be different.")
    if from_loc.outlet_id not in ctx.scope_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Outlet outside active staff grants (SEC-02).")
    if not (from_loc.active and to_loc.active) or "transit" in {from_loc.location_type, to_loc.location_type}:
        raise AppError(409, "LOCATION_NOT_USABLE", "Choose active locations; the transit location is used automatically.")
    outlet = (await db.execute(select(Outlet).where(Outlet.id == from_loc.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "TRF")

    tr = Transfer(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="draft",
        from_id=from_id,
        to_id=to_id,
        dispatched_by=ctx.user.id,
        lines=_transfer_lines(payload.get("lines") or []),
    )
    db.add(tr)
    await db.commit()
    return ok(serialize_model(tr))


@router.get("/transfers/{tr_id}")
async def get_transfer(
    tr_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:V")),
    db: AsyncSession = Depends(get_db),
):
    tr = (await db.execute(select(Transfer).where(Transfer.id == tr_id, Transfer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tr:
        raise AppError(404, "NOT_FOUND", "Transfer not found.")
    return ok(serialize_model(tr))


@router.patch("/transfers/{tr_id}")
async def update_transfer(
    tr_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:U")),
    db: AsyncSession = Depends(get_db),
):
    tr = (await db.execute(select(Transfer).where(Transfer.id == tr_id, Transfer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tr or tr.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft transfers can be edited.")
    check_row_version(tr, payload)
    if "lines" in payload and payload["lines"] is not None:
        tr.lines = _transfer_lines(payload["lines"])
    tr.row_version += 1
    await db.commit()
    return ok(serialize_model(tr))


@router.post("/transfers/{tr_id}/dispatch")
async def dispatch_transfer(
    tr_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PUR-027 / FR-095 / AC-095 / TS-044:
    Decrement origin location by sent quantity and increment transit location by sent quantity.
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"tr_dispatch:{tr_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    tr = (await db.execute(select(Transfer).where(Transfer.id == tr_id, Transfer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tr or tr.status != "draft":
        raise AppError(409, "INVALID_STATE", "Only draft transfers can be dispatched.")
    if not tr.lines:
        raise AppError(422, "TRANSFER_LINES_REQUIRED", "Add at least one ingredient to the transfer.")

    from_loc = (await db.execute(select(Location).where(Location.id == tr.from_id))).scalar_one()
    transit_loc = (
        await db.execute(
            select(Location).where(Location.outlet_id == from_loc.outlet_id, Location.location_type == "transit")
        )
    ).scalars().first()
    if not transit_loc:
        transit_loc = Location(
            tenant_id=ctx.tenant_id,
            outlet_id=from_loc.outlet_id,
            location_code=f"TRANSIT-{str(from_loc.outlet_id)[:4].upper()}",
            name="Transit Location",
            location_type="transit",
        )
        db.add(transit_loc)
        await db.flush()

    now = datetime.now(timezone.utc)
    dispatched_lines = []
    for line in tr.lines or []:
        ing_id = uuid.UUID(str(line["ingredient_id"]))
        qty = q_qty(line["quantity"])
        ing = (await db.execute(select(Ingredient).where(Ingredient.id == ing_id))).scalar_one()
        taken = await _take_first_expiring(db, ing, [from_loc.id], qty, await _trading_today(db, from_loc.outlet_id))
        avg_uc = (sum((take * Decimal(str(lot.unit_cost)) for lot, take in taken), Decimal("0")) / qty).quantize(Decimal("0.000001"))
        # The mixed quantity keeps the earliest expiry, so it is used in time at the destination
        expiry = min((lot.expiry for lot, _ in taken if lot.expiry), default=None)
        for sl, take in taken:
            db.add(
                Movement(
                    tenant_id=ctx.tenant_id,
                    outlet_id=from_loc.outlet_id,
                    created_by=ctx.user.id,
                    lot_id=sl.id,
                    signed_qty=-take,
                    source_ref=tr.doc_no,
                    event_type="transfer_out",
                    occurred_at=now,
                )
            )

        t_lot = Lot(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            ingredient_id=ing_id,
            location_id=transit_loc.id,
            lot_code=f"TRN-{tr.doc_no}-{ing.sku}"[:64],
            expiry=expiry,
            received_at=now,
            state_code="eligible",
            unit_cost=avg_uc,
            eligible_from=now,
            current_qty=qty,
        )
        db.add(t_lot)
        await db.flush()
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=from_loc.outlet_id,
                created_by=ctx.user.id,
                lot_id=t_lot.id,
                signed_qty=qty,
                source_ref=tr.doc_no,
                event_type="transfer_in_transit",
                occurred_at=now,
            )
        )
        dispatched_lines.append({**line, "transit_lot_id": str(t_lot.id), "unit_cost": float(avg_uc), "expiry": expiry.isoformat() if expiry else None})

    tr.lines = dispatched_lines
    tr.transit_location_id = transit_loc.id
    tr.dispatched_by = ctx.user.id
    tr.status = "dispatched"
    tr.row_version += 1
    res = ok(serialize_model(tr))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"tr_dispatch:{tr_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/transfers/{tr_id}/receive")
async def receive_transfer(
    tr_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-PUR-028 / FR-095, FR-096 / AC-096 / WF-09:
    Move received quantity into destination location; if received < sent (e.g. 950g vs 1000g), keep 50g discrepancy visible!
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"tr_receive:{tr_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    tr = (await db.execute(select(Transfer).where(Transfer.id == tr_id, Transfer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tr or tr.status not in {"dispatched", "disputed"}:
        raise AppError(409, "INVALID_STATE", "Only dispatched or disputed transfers can be received.")

    to_loc = (await db.execute(select(Location).where(Location.id == tr.to_id))).scalar_one()
    if to_loc.outlet_id not in ctx.scope_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Only staff of the destination outlet can receive this transfer (SEC-02).")
    if tr.received_lines:
        return await _settle_transfer_difference(db, ctx, tr, to_loc, payload, idempotency_key)
    rec_input = {str(r["ingredient_id"]): q_qty(r["received_qty"]) for r in (payload.get("received_lines") or [])}
    now = datetime.now(timezone.utc)
    rec_lines_out = []
    discrepancies: dict[str, float] = {}

    for l in tr.lines or []:
        ing_id = uuid.UUID(str(l["ingredient_id"]))
        sent_qty = q_qty(l["quantity"])
        rec_qty = rec_input.get(str(ing_id), sent_qty)
        if rec_qty < Decimal("0") or rec_qty > sent_qty:
            raise AppError(422, "INVALID_RECEIVED_QTY", "The received quantity must be between zero and the quantity sent (FR-096).")
        sku = (await db.execute(select(Ingredient.sku).where(Ingredient.id == ing_id))).scalar_one()
        diff = q_qty(sent_qty - rec_qty)
        if diff != Decimal("0"):
            discrepancies[str(ing_id)] = float(diff)

        if l.get("transit_lot_id"):
            tlot = (await db.execute(select(Lot).where(Lot.id == uuid.UUID(str(l["transit_lot_id"]))).with_for_update())).scalar_one_or_none()
            if tlot:
                # Deduct only received_qty so unresolved difference stays visible in transit/investigation (FR-096)
                deduct = min(Decimal(str(tlot.current_qty)), rec_qty)
                tlot.current_qty = q_qty(Decimal(str(tlot.current_qty)) - deduct)
                db.add(
                    Movement(
                        tenant_id=ctx.tenant_id,
                        outlet_id=to_loc.outlet_id,
                        created_by=ctx.user.id,
                        lot_id=tlot.id,
                        signed_qty=-deduct,
                        source_ref=tr.doc_no,
                        event_type="transfer_transit_clear",
                        occurred_at=now,
                    )
                )

        rec_lines_out.append({"ingredient_id": str(ing_id), "sent_qty": float(sent_qty), "received_qty": float(rec_qty), "discrepancy": float(diff)})
        if rec_qty == Decimal("0"):
            continue
        dest_lot = Lot(
            tenant_id=ctx.tenant_id,
            created_by=ctx.user.id,
            ingredient_id=ing_id,
            location_id=to_loc.id,
            lot_code=f"RCV-{tr.doc_no}-{sku}"[:64],
            expiry=date.fromisoformat(l["expiry"]) if l.get("expiry") else None,
            received_at=now,
            state_code="eligible",
            unit_cost=Decimal(str(l.get("unit_cost", "0"))),
            eligible_from=now,
            current_qty=rec_qty,
        )
        db.add(dest_lot)
        await db.flush()
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=to_loc.outlet_id,
                created_by=ctx.user.id,
                lot_id=dest_lot.id,
                signed_qty=rec_qty,
                source_ref=tr.doc_no,
                event_type="transfer_in",
                occurred_at=now,
            )
        )

    tr.received_by = ctx.user.id
    tr.received_lines = rec_lines_out
    tr.discrepancy_summary = discrepancies
    tr.status = "disputed" if discrepancies else "received"
    tr.row_version += 1

    res = ok(serialize_model(tr))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"tr_receive:{tr_id}", idempotency_key, payload, res)
    await db.commit()
    return res


async def _settle_transfer_difference(
    db: AsyncSession, ctx: CurrentUserContext, tr: Transfer, to_loc: Location, payload: dict[str, Any], idempotency_key: str | None
) -> dict[str, Any]:
    """After the investigation the missing quantity leaves transit as a recorded loss, and the transfer is complete."""
    if not ctx.can("PUR", "approve"):
        raise AppError(403, "PERMISSION_DENIED", "A supervisor or stock lead closes a disputed transfer.")
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise AppError(422, "REASON_REQUIRED", "Describe the outcome of the investigation (FR-096).")
    loss = Decimal("0")
    outlet_id = to_loc.outlet_id
    for line in tr.lines or []:
        lot = (await db.execute(select(Lot).where(Lot.id == uuid.UUID(str(line["transit_lot_id"]))).with_for_update())).scalar_one()
        missing = Decimal(str(lot.current_qty))
        if missing <= Decimal("0"):
            continue
        outlet_id = await _lot_outlet_id(db, lot)
        lot.current_qty = Decimal("0")
        lot.row_version += 1
        cost = q_money(missing * Decimal(str(lot.unit_cost)), "0.0001")
        loss += cost
        db.add(
            Movement(
                tenant_id=ctx.tenant_id, outlet_id=outlet_id, created_by=ctx.user.id, lot_id=lot.id, signed_qty=-missing, source_ref=tr.doc_no, event_type="waste"
            )
        )
        unit = (await db.execute(select(Ingredient.base_unit).where(Ingredient.id == lot.ingredient_id))).scalar_one()
        db.add(
            Waste(
                tenant_id=ctx.tenant_id,
                outlet_id=outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                quantity=missing,
                unit_code=unit,
                reason_code="TRANSFER_LOSS",
                already_issued=False,
                approved_by=ctx.user.id,
                cost_amount=cost,
            )
        )
    await _post_stock_value(db, ctx, outlet_id, f"TRF-LOSS:{tr.doc_no}", -loss, f"Transfer loss {tr.doc_no}")
    tr.discrepancy_summary = {**(tr.discrepancy_summary or {}), "resolution": reason}
    tr.status = "received"
    tr.row_version += 1
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "TRANSFER_DIFFERENCE_SETTLED", str(tr.id), {"reason": reason, "loss": str(loss)}, outlet_id=outlet_id
    )
    res = ok(serialize_model(tr))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"tr_receive:{tr.id}", idempotency_key, payload, res)
    await db.commit()
    return res


async def _post_stock_value(db: AsyncSession, ctx: CurrentUserContext, outlet_id: uuid.UUID, event_ref: str, value: Decimal, text: str) -> None:
    """Loss (negative) or gain (positive) of stock value: waste account against inventory."""
    amount = q_money(abs(value), "0.0001")
    if amount == Decimal("0"):
        return
    outlet = (await db.execute(select(Outlet).where(Outlet.id == outlet_id))).scalar_one()
    debit, credit = ("503", "130") if value < 0 else ("130", "503")
    await post_balanced_journal(
        db=db,
        tenant_id=ctx.tenant_id,
        outlet_id=outlet_id,
        event_ref=event_ref,
        currency=outlet.base_currency,
        posting_date=await _trading_today(db, outlet_id),
        lines=[
            {"account_code": debit, "debit": amount, "credit": Decimal("0"), "description": text},
            {"account_code": credit, "debit": Decimal("0"), "credit": amount, "description": text},
        ],
        created_by=ctx.user.id,
    )


@router.post("/transfers/{tr_id}/dispute")
async def dispute_transfer(
    tr_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:M")),
    db: AsyncSession = Depends(get_db),
):
    tr = (await db.execute(select(Transfer).where(Transfer.id == tr_id, Transfer.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not tr or tr.status != "dispatched":
        raise AppError(409, "INVALID_STATE", "Only dispatched transfers can be disputed.")
    tr.status = "disputed"
    tr.discrepancy_summary = {"reason": str(payload.get("reason") or "Quantity discrepancy under investigation")}
    tr.row_version += 1
    await db.commit()
    return ok(serialize_model(tr))


@router.get("/transfers/{tr_id}/history")
async def transfer_history(
    tr_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("pur.transfers:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, tr_id)


# ─── M12 Waste, Counts, Count Lines & Adjustments (API-CNT-001..024) ───────

@router.get("/waste")
async def list_waste(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("cnt.waste:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Waste), Waste, ctx, outlet_id).order_by(Waste.created_at.desc())
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _mask_cost_dict(serialize_model(r), ctx))


@router.get("/waste/{waste_id}")
async def get_waste(
    waste_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.waste:V")),
    db: AsyncSession = Depends(get_db),
):
    w = (await db.execute(select(Waste).where(Waste.id == waste_id, Waste.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not w:
        raise AppError(404, "NOT_FOUND", "Waste record not found.")
    return ok(_mask_cost_dict(serialize_model(w), ctx))


@router.post("/waste/record")
async def record_waste(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.waste:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-CNT-004 / FR-097, FR-098 / AC-097, AC-098 / TS-045 / EX-06:
    - Require reason_code and unit_code for spoilage (missing reason -> 422!).
    - Distinguish unissued stock waste (deducts lot balance + posts DR 503 Waste / CR 130 Inventory)
      from already_issued prepared items (records operational loss with ZERO second stock deduction!).
    """
    cached = await check_idempotency(db, ctx.tenant_id, "waste_record", idempotency_key, payload)
    if cached is not None:
        return cached

    reason = str(payload.get("reason_code") or "").strip()
    unit_code = str(payload.get("unit_code") or "").strip()
    if not reason or not unit_code:
        raise AppError(422, "REASON_AND_UNIT_REQUIRED", "Both reason_code and unit_code are mandatory for waste/spoilage (FR-098 / AC-098).")

    lot_id = uuid.UUID(str(payload["lot_id"]))
    lot = (await db.execute(select(Lot).where(Lot.id == lot_id, Lot.tenant_id == ctx.tenant_id).with_for_update())).scalar_one_or_none()
    if not lot:
        raise AppError(404, "LOT_NOT_FOUND", "Lot not found.")
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == lot.ingredient_id))).scalar_one()
    base_qty = convert_to_base_unit(payload["quantity"], unit_code, ing.base_unit)
    if base_qty <= Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "Waste quantity must be positive.")

    outlet_id = await _lot_outlet_id(db, lot)
    ticket_item_id = uuid.UUID(str(payload["ticket_item_id"])) if payload.get("ticket_item_id") else None
    already_issued = ticket_item_id is not None or bool(payload.get("already_issued"))
    if already_issued:
        # The station already issued these ingredients: the loss is recorded, and stock moves only once (FR-097).
        used = (
            await db.execute(select(UsageEvent).where(UsageEvent.lot_id == lot.id, UsageEvent.ticket_item_id == ticket_item_id))
        ).scalars().all() if ticket_item_id else []
        issued = sum((Decimal(str(u.quantity)) for u in used), Decimal("0"))
        if base_qty > issued:
            raise AppError(409, "NOT_ISSUED", "Name the prepared item whose ingredients were issued from this lot (FR-097).")
    cost_amt = q_money(base_qty * Decimal(str(lot.unit_cost)), "0.0001")

    if not already_issued:
        if Decimal(str(lot.current_qty)) < base_qty:
            raise AppError(409, "INSUFFICIENT_LOT_BALANCE", "Unissued waste exceeds lot balance.")
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) - base_qty)
        lot.row_version += 1
        db.add(
            Movement(
                tenant_id=ctx.tenant_id,
                outlet_id=outlet_id,
                created_by=ctx.user.id,
                lot_id=lot.id,
                signed_qty=-base_qty,
                source_ref=f"WASTE:{reason}"[:64],
                event_type="waste",
            )
        )
        await _post_stock_value(db, ctx, outlet_id, f"WASTE:{uuid.uuid4().hex[:10]}", -cost_amt, f"Stock spoilage {reason}, lot {lot.lot_code}")

    w = Waste(
        tenant_id=ctx.tenant_id,
        outlet_id=outlet_id,
        created_by=ctx.user.id,
        lot_id=lot.id,
        ticket_item_id=ticket_item_id,
        quantity=base_qty,
        unit_code=ing.base_unit,
        reason_code=reason,
        already_issued=already_issued,
        cost_amount=cost_amt,
    )
    db.add(w)
    await db.flush()
    res = ok(_mask_cost_dict(serialize_model(w), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "waste_record", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/waste/{waste_id}/approve")
async def approve_waste(
    waste_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.waste:A")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"waste_approve:{waste_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    w = (await db.execute(select(Waste).where(Waste.id == waste_id, Waste.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not w:
        raise AppError(404, "NOT_FOUND", "Waste record not found.")
    if w.approved_by is not None:
        raise AppError(409, "INVALID_STATE", "This waste record is already approved.")
    if w.created_by == ctx.user.id:
        raise AppError(409, "SEPARATION_OF_DUTIES", "Someone other than the person who recorded the waste must approve it (SEC-05).")
    w.approved_by = ctx.user.id
    w.row_version += 1
    res = ok(_mask_cost_dict(serialize_model(w), ctx))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"waste_approve:{waste_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/waste/{waste_id}/history")
async def waste_history(
    waste_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.waste:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, waste_id)


async def _latest_passes(db: AsyncSession, count_id: uuid.UUID) -> dict[uuid.UUID, CountLine]:
    """The last observation per ingredient; earlier passes stay visible but no longer decide the difference (FR-102)."""
    rows = (await db.execute(select(CountLine).where(CountLine.count_id == count_id).order_by(CountLine.pass_no.asc()))).scalars().all()
    return {cl.ingredient_id: cl for cl in rows}


async def _compute_location_book_balances_at_cutoff(db: AsyncSession, location_id: uuid.UUID, cutoff_at: datetime) -> dict[str, str]:
    """FR-099 / AC-099 / TS-046: Reconstruct exact location book balance per ingredient using only movements <= cutoff_at."""
    lots = (await db.execute(select(Lot).where(Lot.location_id == location_id))).scalars().all()
    if not lots:
        return {}
    lot_map = {l.id: l for l in lots}
    movs = (
        await db.execute(
            select(Movement).where(
                Movement.lot_id.in_(list(lot_map.keys())),
                Movement.occurred_at <= cutoff_at,
            )
        )
    ).scalars().all()
    bal_by_ing: dict[str, Decimal] = {}
    for m in movs:
        ing_k = str(lot_map[m.lot_id].ingredient_id)
        bal_by_ing[ing_k] = bal_by_ing.get(ing_k, Decimal("0")) + Decimal(str(m.signed_qty))
    return {k: str(q_qty(v)) for k, v in bal_by_ing.items()}


def _hides_expected(c: Count, ctx: CurrentUserContext) -> bool:
    """A blind counter sees no expected quantity before entering an observation (FR-100)."""
    return bool(c.blind_mode) and c.status in {"planned", "frozen"} and not _is_count_reviewer(ctx)


def _is_count_reviewer(ctx: CurrentUserContext) -> bool:
    return any(r in {"ADM", "LEAD", "FIN", "AUD"} for r in ctx.role_codes)


def _serialize_line_for_user(cl: CountLine, c: Count, ctx: CurrentUserContext) -> dict[str, Any]:
    d = serialize_model(cl)
    if _hides_expected(c, ctx):
        for key in ("expected_qty", "expected_qty_str", "variance_qty", "variance_qty_str"):
            if key in d:
                d[key] = None
    return d


def _serialize_count_for_user(c: Count, ctx: CurrentUserContext) -> dict[str, Any]:
    """FR-100 / AC-100: Hide expected snapshot_balances from blind counters before submission!"""
    d = serialize_model(c)
    # The book balances cover items not counted yet, so they stay hidden until the review is finished.
    if c.blind_mode and c.status in {"planned", "frozen", "counted"} and not _is_count_reviewer(ctx):
        d["snapshot_balances"] = {}
    return d


@router.get("/counts")
async def list_counts(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Count), Count, ctx, outlet_id).order_by(Count.cutoff_at.desc())
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _serialize_count_for_user(r, ctx))


@router.post("/counts", status_code=201)
async def create_count(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:C")),
    db: AsyncSession = Depends(get_db),
):
    loc_id = uuid.UUID(str(payload["location_id"]))
    loc = (await db.execute(select(Location).where(Location.id == loc_id, Location.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not loc:
        raise AppError(404, "LOCATION_NOT_FOUND", "Location not found.")
    outlet = (await db.execute(select(Outlet).where(Outlet.id == loc.outlet_id))).scalar_one()
    cutoff = datetime.now(timezone.utc)
    snap = await _compute_location_book_balances_at_cutoff(db, loc.id, cutoff)
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "CNT")

    cnt = Count(
        tenant_id=ctx.tenant_id,
        outlet_id=loc.outlet_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="planned",
        location_id=loc.id,
        cutoff_at=cutoff,
        counted_by=ctx.user.id,
        scope_code=str(payload.get("scope_code") or "FULL_LOCATION"),
        blind_mode=bool(payload.get("blind_mode", True)),
        snapshot_balances=snap,
    )
    db.add(cnt)
    await db.commit()
    return ok(_serialize_count_for_user(cnt, ctx))


@router.get("/counts/{count_id}")
async def get_count(
    count_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:V")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Count).where(Count.id == count_id, Count.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Count not found.")
    lines = (await db.execute(select(CountLine).where(CountLine.count_id == c.id).order_by(CountLine.pass_no.asc()))).scalars().all()
    d = _serialize_count_for_user(c, ctx)
    d["count_lines"] = [_serialize_line_for_user(cl, c, ctx) for cl in lines]
    return ok(d)


@router.patch("/counts/{count_id}")
async def update_count(
    count_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:U")),
    db: AsyncSession = Depends(get_db),
):
    c = (await db.execute(select(Count).where(Count.id == count_id, Count.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c or c.status == "closed":
        raise AppError(409, "INVALID_STATE", "Closed counts cannot be edited.")
    check_row_version(c, payload)
    if "scope_code" in payload and payload["scope_code"]:
        c.scope_code = str(payload["scope_code"])
    c.row_version += 1
    await db.commit()
    return ok(_serialize_count_for_user(c, ctx))


@router.post("/counts/{count_id}/freeze")
async def freeze_count(
    count_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CNT-010 / FR-099 / AC-099: Freeze cutoff snapshot isolating post-cutoff movements."""
    c = (await db.execute(select(Count).where(Count.id == count_id, Count.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Count not found.")
    if c.status != "planned":
        raise AppError(409, "INVALID_STATE", "Only a planned count can be frozen; its book balance never changes afterwards (FR-099).")
    cutoff = datetime.now(timezone.utc)
    c.cutoff_at = cutoff
    c.snapshot_balances = await _compute_location_book_balances_at_cutoff(db, c.location_id, cutoff)
    c.status = "frozen"
    c.row_version += 1
    await db.commit()
    return ok(_serialize_count_for_user(c, ctx))


@router.post("/counts/{count_id}/close")
async def close_count(
    count_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:M")),
    db: AsyncSession = Depends(get_db),
):
    cached = await check_idempotency(db, ctx.tenant_id, f"count_close:{count_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    c = (await db.execute(select(Count).where(Count.id == count_id, Count.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not c:
        raise AppError(404, "NOT_FOUND", "Count not found.")
    if c.status not in {"counted", "reviewed"}:
        raise AppError(409, "INVALID_STATE", "Count the items before closing.")
    latest = await _latest_passes(db, c.id)
    if not latest:
        raise AppError(409, "NOTHING_COUNTED", "Count the items before closing.")
    open_lines = []
    for cl in latest.values():
        if Decimal(str(cl.variance_qty)) == Decimal("0"):
            continue
        posted = (await db.execute(select(Adjustment.id).where(Adjustment.line_id == cl.id, Adjustment.status == "posted"))).first()
        if not posted:
            open_lines.append(str(cl.id))
    note = str(payload.get("review_note") or "").strip()
    if open_lines and not (note and ctx.can("CNT", "approve") and ctx.user.id not in {cl.observer_id for cl in latest.values()}):
        raise AppError(
            409, "VARIANCE_REVIEW_REQUIRED", "Post an approved adjustment for each difference, or have a reviewer accept them with a note.",
            details={"line_ids": open_lines},
        )
    if note:
        await record_audit_event(
            db, ctx.tenant_id, ctx.user.login_name, "COUNT_DIFFERENCES_ACCEPTED", str(c.id), {"note": note, "lines": open_lines}, outlet_id=c.outlet_id
        )
    c.status = "closed"
    c.row_version += 1
    res = ok(serialize_model(c))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"count_close:{count_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/counts/{count_id}/history")
async def count_history(
    count_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.counts:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, count_id)


@router.get("/count-lines")
async def list_count_lines(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    count_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("cnt.count_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(CountLine).where(CountLine.tenant_id == ctx.tenant_id).order_by(CountLine.pass_no.asc(), CountLine.created_at.asc())
    if count_id:
        stmt = stmt.where(CountLine.count_id == count_id)
    counts = {c.id: c for c in (await db.execute(select(Count))).scalars()}
    return await paginate_query(db, stmt, page, page_size, serializer=lambda r: _serialize_line_for_user(r, counts[r.count_id], ctx))


@router.get("/count-lines/{cl_id}")
async def get_count_line(
    cl_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.count_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    cl = (await db.execute(select(CountLine).where(CountLine.id == cl_id, CountLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "NOT_FOUND", "Count line not found.")
    cnt = (await db.execute(select(Count).where(Count.id == cl.count_id))).scalar_one()
    return ok(_serialize_line_for_user(cl, cnt, ctx))


@router.post("/count-lines/record")
async def record_count_line(
    payload: dict[str, Any] = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.count_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-CNT-016 / FR-101 / AC-101 / TS-047:
    - Expected quantity comes from frozen count snapshot_balances at cutoff_at.
    - Variance = observed (counted_qty) - expected_qty in base unit (e.g. 1945g - 1955g = -10g!).
    """
    cached = await check_idempotency(db, ctx.tenant_id, "count_line_record", idempotency_key, payload)
    if cached is not None:
        return cached
    cid = uuid.UUID(str(payload["count_id"]))
    iid = uuid.UUID(str(payload["ingredient_id"]))
    cnt = (await db.execute(select(Count).where(Count.id == cid, Count.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == iid, Ingredient.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cnt or not ing:
        raise AppError(404, "NOT_FOUND", "Count or ingredient not found.")

    if cnt.status not in {"frozen", "counted"}:
        raise AppError(409, "INVALID_STATE", "Freeze the count first; a reviewed or closed count takes no more entries (FR-099).")
    if ing.id in await _latest_passes(db, cnt.id):
        raise AppError(409, "ALREADY_COUNTED", "This ingredient was counted; use recount to add a second pass (FR-102).")
    snap = cnt.snapshot_balances or {}
    expected = q_qty(snap.get(str(ing.id), "0"))
    unit_in = str(payload.get("unit_code") or ing.base_unit)
    counted = convert_to_base_unit(payload["counted_qty"], unit_in, ing.base_unit)
    if counted < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "A counted quantity cannot be negative.")
    variance = q_qty(counted - expected)

    cl = CountLine(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        count_id=cnt.id,
        ingredient_id=ing.id,
        counted_qty=counted,
        expected_qty=expected,
        variance_qty=variance,
        pass_no=1,
        observer_id=ctx.user.id,
    )
    if cnt.status == "frozen":
        cnt.status = "counted"
        cnt.counted_by = ctx.user.id
        cnt.row_version += 1
    db.add(cl)
    await db.flush()
    res = ok(serialize_model(cl))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, "count_line_record", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/count-lines/{cl_id}/recount")
async def recount_line(
    cl_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("cnt.count_lines:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CNT-015 / FR-102 / AC-102: Create pass 2+ observation while preserving pass 1 intact."""
    orig = (await db.execute(select(CountLine).where(CountLine.id == cl_id, CountLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not orig:
        raise AppError(404, "NOT_FOUND", "Original count line not found.")
    cnt = (await db.execute(select(Count).where(Count.id == orig.count_id))).scalar_one()
    if cnt.status != "counted":
        raise AppError(409, "INVALID_STATE", "Only a count that is waiting for review can be recounted.")
    if (
        await db.execute(
            select(Adjustment.id)
            .join(CountLine, CountLine.id == Adjustment.line_id)
            .where(CountLine.count_id == orig.count_id, CountLine.ingredient_id == orig.ingredient_id, Adjustment.status.in_(["approved", "posted"]))
        )
    ).first():
        raise AppError(409, "VARIANCE_ALREADY_ADJUSTED", "The difference was already approved for correction.")
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == orig.ingredient_id))).scalar_one()
    max_p = (
        await db.execute(
            select(func.coalesce(func.max(CountLine.pass_no), 1)).where(
                CountLine.count_id == orig.count_id, CountLine.ingredient_id == orig.ingredient_id
            )
        )
    ).scalar_one()
    counted = convert_to_base_unit(payload["counted_qty"], str(payload.get("unit_code") or ing.base_unit), ing.base_unit)
    if counted < Decimal("0"):
        raise AppError(422, "INVALID_QUANTITY", "A counted quantity cannot be negative.")
    variance = q_qty(counted - Decimal(str(orig.expected_qty)))
    pass2 = CountLine(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        count_id=orig.count_id,
        ingredient_id=orig.ingredient_id,
        counted_qty=counted,
        expected_qty=orig.expected_qty,
        variance_qty=variance,
        pass_no=int(max_p) + 1,
        observer_id=ctx.user.id,
    )
    db.add(pass2)
    await db.commit()
    return ok({"original_pass": serialize_model(orig), "recount_pass": serialize_model(pass2)})


@router.get("/count-lines/{cl_id}/history")
async def count_line_history(
    cl_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.count_lines:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, cl_id)


@router.get("/adjustments")
async def list_adjustments(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = apply_outlet_scope(select(Adjustment), Adjustment, ctx, outlet_id).order_by(Adjustment.created_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.post("/adjustments", status_code=201)
async def create_adjustment(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:C")),
    db: AsyncSession = Depends(get_db),
):
    lid = uuid.UUID(str(payload["line_id"]))
    cl = (await db.execute(select(CountLine).where(CountLine.id == lid, CountLine.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not cl:
        raise AppError(404, "COUNT_LINE_NOT_FOUND", "Count line not found.")
    cnt = (await db.execute(select(Count).where(Count.id == cl.count_id))).scalar_one()
    outlet = (await db.execute(select(Outlet).where(Outlet.id == cnt.outlet_id))).scalar_one()
    doc_no = await next_document_number(db, ctx.tenant_id, outlet.code, "ADJ")

    if (await _latest_passes(db, cnt.id))[cl.ingredient_id].id != cl.id:
        raise AppError(409, "SUPERSEDED_BY_RECOUNT", "A later recount replaced this observation; request the correction from that one (FR-102).")
    if cnt.status == "closed":
        raise AppError(409, "INVALID_STATE", "The count is closed.")
    # The correction is always the measured difference (FR-101, FR-104)
    delta = q_qty(cl.variance_qty)
    if delta == Decimal("0"):
        raise AppError(422, "NO_VARIANCE", "This ingredient has no difference to correct.")
    if (await db.execute(select(Adjustment.id).where(Adjustment.line_id == cl.id))).first():
        raise AppError(409, "ADJUSTMENT_EXISTS", "A correction for this difference already exists (FR-104).")
    adj = Adjustment(
        tenant_id=ctx.tenant_id,
        outlet_id=cnt.outlet_id,
        created_by=ctx.user.id,
        doc_no=doc_no,
        status="requested",
        line_id=cl.id,
        requested_by=ctx.user.id,
        delta=delta,
        reason_code=str(payload.get("reason_code") or "COUNT_VARIANCE"),
    )
    db.add(adj)
    await db.commit()
    return ok(serialize_model(adj))


@router.get("/adjustments/{adj_id}")
async def get_adjustment(
    adj_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:V")),
    db: AsyncSession = Depends(get_db),
):
    adj = (await db.execute(select(Adjustment).where(Adjustment.id == adj_id, Adjustment.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not adj:
        raise AppError(404, "NOT_FOUND", "Adjustment not found.")
    return ok(serialize_model(adj))


@router.patch("/adjustments/{adj_id}")
async def update_adjustment(
    adj_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:U")),
    db: AsyncSession = Depends(get_db),
):
    adj = (await db.execute(select(Adjustment).where(Adjustment.id == adj_id, Adjustment.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not adj or adj.status != "requested":
        raise AppError(409, "INVALID_STATE", "Only requested adjustments can be modified.")
    check_row_version(adj, payload)
    if "reason_code" in payload and payload["reason_code"]:
        adj.reason_code = str(payload["reason_code"])
    adj.row_version += 1
    await db.commit()
    return ok(serialize_model(adj))


@router.post("/adjustments/{adj_id}/approve")
async def approve_adjustment(
    adj_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:A")),
    db: AsyncSession = Depends(get_db),
):
    """
    API-CNT-022 / FR-103 / AC-103 / TS-048 / TS-084 / SEC-05:
    Requester and count observer CANNOT independently approve their own stock correction!
    """
    cached = await check_idempotency(db, ctx.tenant_id, f"adj_approve:{adj_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    adj = (await db.execute(select(Adjustment).where(Adjustment.id == adj_id, Adjustment.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not adj:
        raise AppError(404, "NOT_FOUND", "Adjustment not found.")
    if adj.status != "requested":
        raise AppError(409, "INVALID_STATE", f"Adjustment is already '{adj.status}'.")

    cl = (await db.execute(select(CountLine).where(CountLine.id == adj.line_id))).scalar_one()
    if ctx.user.id in {adj.requested_by, cl.observer_id}:
        raise AppError(
            409,
            "SEPARATION_OF_DUTIES",
            "Observer or requester cannot approve their own stock variance correction (FR-103 / TS-048 / TS-084).",
        )

    adj.approved_by = ctx.user.id
    adj.status = "approved"
    adj.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "ADJUSTMENT_APPROVED", str(adj.id), serialize_model(adj), outlet_id=adj.outlet_id)
    res = ok(serialize_model(adj))
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"adj_approve:{adj_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.post("/adjustments/{adj_id}/post")
async def post_adjustment(
    adj_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:M")),
    db: AsyncSession = Depends(get_db),
):
    """API-CNT-023 / FR-104 / AC-104 / EX-06: Post exactly ONE adjustment movement against an approved variance."""
    cached = await check_idempotency(db, ctx.tenant_id, f"adj_post:{adj_id}", idempotency_key, payload)
    if cached is not None:
        return cached
    adj = (
        await db.execute(select(Adjustment).where(Adjustment.id == adj_id, Adjustment.tenant_id == ctx.tenant_id).with_for_update())
    ).scalar_one_or_none()
    if not adj:
        raise AppError(404, "NOT_FOUND", "Adjustment not found.")
    if adj.status == "posted":
        return ok(serialize_model(adj))
    if adj.status != "approved":
        raise AppError(409, "APPROVAL_REQUIRED", "Stock adjustment requires independent approval before posting (FR-103).")

    # Prevent duplicate adjustment posting against the same count_line (FR-104)
    already_posted = (
        await db.execute(
            select(Adjustment).where(Adjustment.line_id == adj.line_id, Adjustment.status == "posted", Adjustment.id != adj.id)
        )
    ).scalar_one_or_none()
    if already_posted:
        raise AppError(409, "VARIANCE_ALREADY_ADJUSTED", "An adjustment has already been posted against this count variance (FR-104).")

    cl = (await db.execute(select(CountLine).where(CountLine.id == adj.line_id))).scalar_one()
    cnt = (await db.execute(select(Count).where(Count.id == cl.count_id))).scalar_one()

    delta = Decimal(str(adj.delta))
    lots = (
        await db.execute(select(Lot).where(Lot.location_id == cnt.location_id, Lot.ingredient_id == cl.ingredient_id).with_for_update())
    ).scalars().all()
    # First-expiring lots first: missing stock is most likely gone from the lot in use.
    lots = sorted(lots, key=lambda x: (x.state_code != "eligible", x.expiry or date.max, str(x.received_at), str(x.id)))
    ing = (await db.execute(select(Ingredient).where(Ingredient.id == cl.ingredient_id))).scalar_one()
    changes: list[tuple[Lot, Decimal]] = []
    if delta > Decimal("0"):
        if not lots:
            new_lot = Lot(
                tenant_id=ctx.tenant_id,
                created_by=ctx.user.id,
                ingredient_id=cl.ingredient_id,
                location_id=cnt.location_id,
                lot_code=f"ADJ-{adj.doc_no}",
                state_code="eligible",
                unit_cost=ing.average_cost,
                current_qty=Decimal("0"),
            )
            db.add(new_lot)
            await db.flush()
            lots = [new_lot]
        changes.append((lots[0], delta))
    else:
        missing = -delta
        for lot in lots:
            take = min(Decimal(str(lot.current_qty)), missing)
            if take > Decimal("0"):
                changes.append((lot, -take))
                missing -= take
        if missing > Decimal("0"):
            raise AppError(409, "NEGATIVE_STOCK_BLOCKED", "Less stock is left than this correction removes; count again.")

    value = Decimal("0")
    for lot, change in changes:
        lot.current_qty = q_qty(Decimal(str(lot.current_qty)) + change)
        lot.row_version += 1
        value += change * Decimal(str(lot.unit_cost))
        mov = Movement(
            tenant_id=ctx.tenant_id,
            outlet_id=cnt.outlet_id,
            created_by=ctx.user.id,
            lot_id=lot.id,
            signed_qty=change,
            source_ref=adj.doc_no,
            event_type="adjustment",
        )
        db.add(mov)
        await db.flush()
        adj.movement_ref = adj.movement_ref or str(mov.id)
    adj.status = "posted"
    adj.row_version += 1
    await db.flush()
    latest = [x for x in (await _latest_passes(db, cnt.id)).values() if Decimal(str(x.variance_qty)) != Decimal("0")]
    done = set((await db.execute(select(Adjustment.line_id).where(Adjustment.line_id.in_([x.id for x in latest]), Adjustment.status == "posted"))).scalars())
    if all(x.id in done for x in latest):
        cnt.status = "reviewed"
        cnt.row_version += 1
    await _post_stock_value(db, ctx, cnt.outlet_id, f"ADJ:{adj.doc_no}", value, f"Count difference {adj.doc_no}")

    d = serialize_model(adj)
    d["lot_balance"] = float(sum((Decimal(str(x.current_qty)) for x in lots), Decimal("0")))
    res = ok(d)
    await save_idempotency(db, ctx.tenant_id, ctx.user.id, f"adj_post:{adj_id}", idempotency_key, payload, res)
    await db.commit()
    return res


@router.get("/adjustments/{adj_id}/history")
async def adjustment_history(
    adj_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("cnt.adjustments:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, adj_id)
