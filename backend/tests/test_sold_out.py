"""The sold-out button of the front office: one outlet, for today or until switched back."""
from datetime import timedelta

from sqlalchemy import select, update

from app.models.iam_mnu_prc import OutletSoldOut
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent


async def _mark(api, variant, sold_out=True, who="cashier", outlet=None, **body):
    return await api.post("/front-office/sold-out", who, {"variant_ids": [variant["id"]], "sold_out": sold_out, **body}, outlet=outlet)


async def _on_sale(api, variant, who="cashier", outlet=None):
    menu = await api.get("/menu/catalog?channel=takeaway", who, outlet=outlet)
    return next(v for i in menu for v in i["variants"] if v["id"] == variant["id"])["available"]


def _line(order, variant):
    return {"order_id": order["id"], "variant_id": variant["id"], "quantity": 1}


async def test_sold_out_stops_the_sale_at_this_outlet_only(api):
    cake = await api.variant("MNU-CAKE")
    order = await api.open_order()
    line = await api.add(order, "MNU-CAKE")
    listed = await _mark(api, cake)
    mark = next(v for i in listed for v in i["variants"] if v["id"] == cake["id"])["sold_out"]
    assert mark["only_today"] is True and mark["by"]
    assert cake["id"] in (await api.get("/front-office/board", "server"))["sold_out"]
    assert not await _on_sale(api, cake)
    await api.refuse("POST", "/order-lines/add", 409, "VARIANT_SOLD_OUT", "cashier", _line(order, cake))
    # What is already on the order may stay or shrink, not grow
    await api.refuse("POST", f"/order-lines/{line['id']}/amend", 409, "VARIANT_SOLD_OUT", "cashier", {"quantity": 2})
    sr = await api.outlet_id("SR01")
    assert await _on_sale(api, cake, "admin", sr)
    assert cake["id"] not in (await api.get("/front-office/board", "admin", outlet=sr))["sold_out"]

    await _mark(api, cake, False, who="barista")
    assert await _on_sale(api, cake)
    await api.post("/order-lines/add", "cashier", _line(order, cake))
    async with api.sessions() as db:
        found = (await db.execute(select(AuditEvent.action_code).where(AuditEvent.source_ref == cake["id"]))).scalars().all()
        assert sorted(found) == ["ITEM_BACK_ON_SALE", "ITEM_SOLD_OUT"]


async def test_mark_for_today_ends_with_the_trading_day(api):
    cake, sandwich = await api.variant("MNU-CAKE"), await api.variant("MNU-SAND")
    await _mark(api, cake)
    await _mark(api, sandwich, only_today=False)
    async with api.sessions() as db:
        await db.execute(
            update(OutletSoldOut).where(OutletSoldOut.business_date.is_not(None)).values(
                business_date=(await db.execute(select(OutletSoldOut.business_date).where(OutletSoldOut.business_date.is_not(None)))).scalar_one() - timedelta(days=1)
            )
        )
        await db.commit()
    assert await _on_sale(api, cake) and not await _on_sale(api, sandwich)
    # Marking it again on the next day replaces the old mark
    await _mark(api, cake)
    await _mark(api, cake, only_today=False)
    assert not await _on_sale(api, cake)


async def test_other_sizes_stay_and_meal_deals_follow(api):
    sizes = [v for v in (await api.item("MNU-LATTE"))["variants"]]
    assert len(sizes) > 1
    await _mark(api, sizes[0])
    assert not await _on_sale(api, sizes[0]) and await _on_sale(api, sizes[1])
    combo = await api.variant("MNU-COMBO-01")
    listed = await api.get("/front-office/sold-out", "cashier")
    assert combo["id"] not in [v["id"] for i in listed for v in i["variants"]]
    order = await api.open_order()
    for part in ((await api.item("MNU-COMBO-01"))["availability"]["combo_components"]):
        await _mark(api, {"id": part["variant_id"]})
        assert not await _on_sale(api, combo)
        await api.refuse("POST", "/order-lines/add", 409, "VARIANT_SOLD_OUT", "cashier", _line(order, combo))
        await _mark(api, {"id": part["variant_id"]}, False)
    assert (await _on_sale(api, combo)) is True


async def test_who_may_mark(api):
    cake = await api.variant("MNU-CAKE")
    for who in ("server", "cashier", "barista", "supervisor"):
        await _mark(api, cake, who=who)
        await _mark(api, cake, False, who=who)
    for who in ("finance", "auditor"):
        await api.refuse("POST", "/front-office/sold-out", 403, "PERMISSION_DENIED", who, {"variant_ids": [cake["id"]], "sold_out": True})
    await api.refuse("POST", "/front-office/sold-out", 422, "VALIDATION_ERROR", "cashier", {"variant_ids": ["x"], "sold_out": True})
    await api.refuse("POST", "/front-office/sold-out", 404, "VARIANT_NOT_FOUND", "cashier", {"variant_ids": [], "sold_out": True})
