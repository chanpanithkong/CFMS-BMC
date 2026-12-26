"""Items that ran out at one outlet (FR-012, FR-017).

`Variant.available` switches a size off everywhere and belongs to the menu manager. The staff of an outlet mark what ran out
there, for the rest of the trading day or until somebody switches it back on. Other outlets keep selling it.
"""
import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.iam_mnu_prc import MenuItem, Outlet, OutletSoldOut, Variant
from app.services.common import compute_trading_date, record_audit_event


def _still_counts(outlet: Outlet):
    today = compute_trading_date(zone_name=outlet.zone, cutoff_hhmm=outlet.trading_cutoff)
    return or_(OutletSoldOut.business_date.is_(None), OutletSoldOut.business_date >= today)


async def marks(db: AsyncSession, outlet: Outlet) -> dict[uuid.UUID, OutletSoldOut]:
    """What the staff marked, without the marks of earlier trading days."""
    rows = (await db.execute(select(OutletSoldOut).where(OutletSoldOut.outlet_id == outlet.id, _still_counts(outlet)))).scalars()
    return {r.variant_id: r for r in rows}


def _components(item: MenuItem) -> set[uuid.UUID]:
    return {uuid.UUID(str(c["variant_id"])) for c in (item.availability or {}).get("combo_components") or []}


async def sold_out_ids(db: AsyncSession, outlet: Outlet) -> set[uuid.UUID]:
    """Every size that cannot be sold here now, with the meal deals that contain one of them."""
    out = set(await marks(db, outlet))
    if out:
        rows = (await db.execute(select(Variant.id, MenuItem).join(MenuItem, MenuItem.id == Variant.item_id).where(MenuItem.tenant_id == outlet.tenant_id, MenuItem.active.is_(True)))).all()
        out |= {variant_id for variant_id, item in rows if _components(item) & out}
    return out


async def is_sold_out(db: AsyncSession, outlet: Outlet, item: MenuItem, variant: Variant) -> bool:
    row = await db.execute(
        select(OutletSoldOut.id).where(OutletSoldOut.outlet_id == outlet.id, OutletSoldOut.variant_id.in_({variant.id, *_components(item)}), _still_counts(outlet)).limit(1)
    )
    return row.first() is not None


async def set_sold_out(db: AsyncSession, outlet: Outlet, variants: list[Variant], sold_out: bool, only_today: bool, actor_id: uuid.UUID, actor: str) -> None:
    before = await marks(db, outlet)
    until = compute_trading_date(zone_name=outlet.zone, cutoff_hhmm=outlet.trading_cutoff) if only_today else None
    changed = [v for v in variants if (v.id in before) != sold_out or (sold_out and before[v.id].business_date != until)]
    if not changed:
        return
    # Also clears marks of earlier days, which no longer count but still hold the place
    await db.execute(delete(OutletSoldOut).where(OutletSoldOut.outlet_id == outlet.id, OutletSoldOut.variant_id.in_([v.id for v in changed])))
    for v in changed:
        if sold_out:
            db.add(OutletSoldOut(tenant_id=outlet.tenant_id, created_by=actor_id, outlet_id=outlet.id, variant_id=v.id, business_date=until))
        await record_audit_event(
            db, outlet.tenant_id, actor, "ITEM_SOLD_OUT" if sold_out else "ITEM_BACK_ON_SALE", str(v.id),
            {"size_code": v.size_code, "until": until.isoformat() if until else None}, outlet_id=outlet.id,
        )
