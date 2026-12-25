"""Acceptance criteria AC-073 to AC-104: recipes, stock, purchasing, waste and counts. One test per criterion."""
from datetime import date, datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select

from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Lot, Movement


async def sent_latte(api, *extra, qty=1):
    order = await api.open_order()
    await api.add(order, "MNU-LATTE", "LRG", ("DAIRY_MILK", *extra), qty=qty)
    await api.pay(order)
    await api.send(order)
    return order, await api.ticket(order, "BAR")


async def start(api, ticket):
    for item in ticket["items"]:
        await api.post(f"/ticket-items/{item['id']}/start", "barista")


async def movements(api, *criteria):
    async with api.sessions() as db:
        return (await db.execute(select(Movement).where(*criteria).execution_options(all_outlets=True))).scalars().all()


async def lots_of(api, sku):
    ingredient = await api.ingredient(sku)
    return await api.get(f"/lots?ingredient_id={ingredient['id']}&page_size=200")


async def new_lot(api, sku, code, qty, location="PP01-STORE", expiry=None, **body):
    """An extra lot, written straight to the database because the stock forms start new lots empty."""
    ingredient, place = await api.ingredient(sku), await api.location(location)
    async with api.sessions() as db:
        tenant = (await db.execute(select(Lot.tenant_id).limit(1).execution_options(all_outlets=True))).scalar_one()
        lot = Lot(tenant_id=tenant, ingredient_id=UUID(ingredient["id"]), location_id=UUID(place["id"]), lot_code=code, expiry=expiry,
                  state_code="eligible", unit_cost=0.012, current_qty=qty, **body)
        db.add(lot)
        await db.commit()
        return str(lot.id)


# ── M09 recipes ─────────────────────────────────────────────────────────────

async def _revision_two(api, quantity=20):
    variant = await api.variant("MNU-LATTE", "LRG")
    recipe = await api.post("/recipes", "chef", {"variant_id": variant["id"], "name": "Large Iced Latte v2", "servings": 1, "yield_unit": "drink"})
    beans = await api.ingredient("ING-BEANS")
    await api.post("/components", "chef", {"recipe_id": recipe["id"], "ingredient_id": beans["id"], "quantity": quantity, "unit_code": "g"})
    return recipe


async def test_ac_073_sent_latte_keeps_its_recipe_revision(api):
    _, ticket = await sent_latte(api)
    recipe = await _revision_two(api)
    await api.post(f"/recipes/{recipe['id']}/publish", "chef", {"auto_retire_prior": True})
    before = await api.stock("ING-BEANS")
    await start(api, ticket)
    assert before - await api.stock("ING-BEANS") == 18
    _, later = await sent_latte(api)
    before = await api.stock("ING-BEANS")
    await start(api, later)
    assert before - await api.stock("ING-BEANS") == 20


async def test_ac_074_two_live_recipes_cannot_overlap(api):
    recipe = await _revision_two(api)
    r = await api.raw("POST", f"/recipes/{recipe['id']}/publish", "chef", json={})
    assert r.status_code == 409, r.text


async def test_ac_075_litres_are_deducted_as_millilitres(api):
    _, ticket = await sent_latte(api)
    before = await api.stock("ING-DAIRY")
    await start(api, ticket)
    assert before - await api.stock("ING-DAIRY") == 180


async def test_ac_076_grams_of_milk_are_refused(api):
    recipe = await _revision_two(api)
    milk = await api.ingredient("ING-DAIRY")
    r = await api.raw("POST", "/components", "chef", json={"recipe_id": recipe["id"], "ingredient_id": milk["id"], "quantity": 180, "unit_code": "g"})
    assert r.status_code == 422 and "UNIT" in r.json()["code"]


async def _syrup_batch(api):
    """900 ml of syrup from USD 4.50 of ingredients: 375 g at USD 0.012."""
    syrup, beans = await api.ingredient("ING-SYRUP"), await api.ingredient("ING-BEANS")
    recipe = await api.post("/recipes", "chef", {"output_ingredient_id": syrup["id"], "name": "Test syrup", "servings": 900, "yield_unit": "ml"})
    await api.post("/components", "chef", {"recipe_id": recipe["id"], "ingredient_id": beans["id"], "quantity": 375, "unit_code": "g"})
    await api.post(f"/recipes/{recipe['id']}/publish", "chef", {"auto_retire_prior": True})
    batch = await api.post("/prep-batches", "chef", {"recipe_id": recipe["id"], "planned_yield": 900, "actual_yield": 900})
    return batch


async def test_ac_077_batch_consumes_inputs_and_creates_its_yield(api):
    syrup, beans = await api.stock("ING-SYRUP"), await api.stock("ING-BEANS")
    batch = await _syrup_batch(api)
    await api.post(f"/prep-batches/{batch['id']}/post", "chef")
    assert await api.stock("ING-SYRUP") - syrup == 900
    assert beans - await api.stock("ING-BEANS") == 375


async def test_ac_078_unit_cost_uses_actual_yield(api):
    batch = await _syrup_batch(api)
    posted = await api.post(f"/prep-batches/{batch['id']}/post", "chef")
    assert float(posted["total_cost"]) == 4.5 and float(posted["unit_cost"]) == 0.005


async def test_ac_079_two_lattes_and_a_shot_use_45_grams(api):
    order = await api.open_order()
    await api.add(order, "MNU-LATTE", "LRG", ("DAIRY_MILK", "EXTRA_SHOT"))
    await api.add(order, "MNU-LATTE", "LRG", ("DAIRY_MILK",))
    await api.pay(order)
    await api.send(order)
    before = await api.stock("ING-BEANS")
    await start(api, await api.ticket(order, "BAR"))
    assert before - await api.stock("ING-BEANS") == 45


async def test_ac_080_duplicate_manual_issue_is_reversed_once(api):
    _, ticket = await sent_latte(api)
    await start(api, ticket)
    lot = next(x for x in await lots_of(api, "ING-BEANS") if float(x["current_qty"]) > 0)
    extra = await api.post(f"/usage-events/{uuid4()}/post", "chef", {"lot_id": lot["id"], "quantity": 18})
    after_duplicate = await api.stock("ING-BEANS")
    await api.refuse("POST", f"/usage-events/{extra['id']}/reverse", 422, "REASON_REQUIRED", "chef")
    await api.post(f"/usage-events/{extra['id']}/reverse", "chef", {"reason": "Issued twice"})
    assert await api.stock("ING-BEANS") - after_duplicate == 18
    await api.refuse("POST", f"/usage-events/{extra['id']}/reverse", 409, "ALREADY_REVERSED", "chef", {"reason": "Again"})


# ── M10 stock ───────────────────────────────────────────────────────────────

async def order_beans(api, packs, price=12):
    supplier = next(s for s in await api.get("/suppliers") if s["approved"] and not s["suspended"])
    beans = await api.ingredient("ING-BEANS")
    order = await api.post("/purchase-orders", "buyer", {
        "supplier_id": supplier["id"], "ordered_lines": [{"ingredient_id": beans["id"], "packs_ordered": packs, "unit_price": price}]})
    await api.post(f"/purchase-orders/{order['id']}/submit", "buyer")
    return await api.post(f"/purchase-orders/{order['id']}/approve", "supervisor")


async def receive(api, order, packs, ref, price=12):
    beans = await api.ingredient("ING-BEANS")
    receipt = await api.post("/goods-receipts", "buyer", {
        "purchase_id": order["id"], "supplier_ref": ref, "accepted_lines": [{"ingredient_id": beans["id"], "packs_accepted": packs, "unit_price": price}]})
    return await api.post(f"/goods-receipts/{receipt['id']}/post", "stock")


async def test_ac_081_two_bags_become_2000_grams(api):
    before = await api.stock("ING-BEANS")
    await receive(api, await order_beans(api, 2), 2, "DN-81")
    assert await api.stock("ING-BEANS") - before == 2000


async def test_ac_082_stock_below_threshold_is_flagged(api):
    beans = await api.ingredient("ING-BEANS")
    assert (beans["available_qty"], float(beans["reorder_level"]), beans["needs_reorder"]) == (1955, 2000, True)
    assert "ING-BEANS" in [i["sku"] for i in (await api.get("/dashboard"))["reorder_queue"]]


async def test_ac_083_earliest_expiry_goes_first(api):
    early = await new_lot(api, "ING-BEANS", "EARLY", 20, "PP01-BAR-BIN", expiry=date.today() + timedelta(days=5))
    _, ticket = await sent_latte(api)
    await start(api, ticket)
    lots = {x["id"]: float(x["current_qty"]) for x in await lots_of(api, "ING-BEANS")}
    assert lots[early] == 2


async def test_ac_084_quarantined_and_expired_lots_do_not_count(api):
    before = await api.stock("ING-BEANS")
    held = await new_lot(api, "ING-BEANS", "HELD", 500)
    assert await api.stock("ING-BEANS") == before + 500
    await api.post(f"/lots/{held}/quarantine", "stock", {"reason": "Damp bag"})
    await new_lot(api, "ING-BEANS", "OLD", 300, expiry=date.today() - timedelta(days=3))
    assert await api.stock("ING-BEANS") == before


async def test_ac_085_balance_is_the_sum_of_movements(api):
    await receive(api, await order_beans(api, 2), 2, "DN-85")
    lot = next(x for x in await lots_of(api, "ING-BEANS") if float(x["current_qty"]) == 2000)
    before = await api.stock("ING-BEANS")
    await start(api, (await sent_latte(api, "EXTRA_SHOT"))[1])
    await start(api, (await sent_latte(api))[1])
    assert before - await api.stock("ING-BEANS") == 45
    for row in await lots_of(api, "ING-BEANS"):
        total = sum(float(m.signed_qty) for m in await movements(api, Movement.lot_id == UUID(row["id"])))
        assert round(total, 4) == float(row["current_qty"])
    assert lot


async def test_ac_086_reversal_keeps_both_entries(api):
    lot = next(x for x in await lots_of(api, "ING-DAIRY"))
    await api.post(f"/usage-events/{uuid4()}/post", "chef", {"lot_id": lot["id"], "quantity": 5})
    wrong = next(m for m in await movements(api, Movement.lot_id == UUID(lot["id"])) if float(m.signed_qty) == -5)
    before = await api.stock("ING-DAIRY")
    fix = await api.post(f"/movements/{wrong.id}/reverse", "stock", {"reason": "Nothing was spilled"})
    assert float(fix["reversal"]["signed_qty"]) == 5 and fix["reversal"]["reversal_id"] == str(wrong.id)
    assert await api.stock("ING-DAIRY") - before == 5
    assert await movements(api, Movement.id == wrong.id)


async def _balance(api, sku, location):
    place = await api.location(location)
    return sum(float(x["current_qty"]) for x in await lots_of(api, sku) if x["location_id"] == place["id"])


async def test_ac_087_receipt_goes_to_the_store_only(api):
    store, prep = await _balance(api, "ING-BEANS", "PP01-STORE"), await _balance(api, "ING-BEANS", "PP01-BAR-BIN")
    await receive(api, await order_beans(api, 1), 1, "DN-87")
    assert await _balance(api, "ING-BEANS", "PP01-STORE") - store == 1000
    assert await _balance(api, "ING-BEANS", "PP01-BAR-BIN") == prep


async def test_ac_088_location_with_stock_cannot_be_retired(api):
    place = await api.post("/locations", "stock", {"location_code": "PP01-TMP", "name": "Temp", "location_type": "store"})
    await new_lot(api, "ING-DAIRY", "ONE-ML", 1, "PP01-TMP")
    r = await api.raw("PATCH", f"/locations/{place['id']}", "stock", json={"active": False})
    assert r.status_code == 409, r.text


# ── M11 purchasing ──────────────────────────────────────────────────────────

async def test_ac_089_suspended_supplier_gets_no_new_order(api):
    supplier = (await api.get("/suppliers"))[0]
    await api.post(f"/suppliers/{supplier['id']}/suspend", "buyer")
    beans = await api.ingredient("ING-BEANS")
    await api.refuse("POST", "/purchase-orders", 409, "SUPPLIER_NOT_APPROVED", "buyer", {
        "supplier_id": supplier["id"], "ordered_lines": [{"ingredient_id": beans["id"], "packs_ordered": 1, "unit_price": 12}]})
    assert supplier["id"] not in [s["id"] for s in await api.get("/suppliers?approved=true")]


async def test_ac_090_old_receipt_still_names_the_supplier(api):
    order = await order_beans(api, 1)
    receipt = await receive(api, order, 1, "DN-90")
    name = (await api.get(f"/goods-receipts/{receipt['id']}"))["supplier_name"]
    await api.post(f"/suppliers/{order['supplier_id']}/suspend", "buyer")
    assert name and (await api.get(f"/goods-receipts/{receipt['id']}"))["supplier_name"] == name


async def test_ac_091_unapproved_order_receives_nothing(api):
    supplier = next(s for s in await api.get("/suppliers") if s["approved"])
    beans = await api.ingredient("ING-BEANS")
    order = await api.post("/purchase-orders", "buyer", {
        "supplier_id": supplier["id"], "ordered_lines": [{"ingredient_id": beans["id"], "packs_ordered": 1, "unit_price": 12}]})
    line = {"ingredient_id": beans["id"], "packs_accepted": 1, "unit_price": 12}
    body = {"purchase_id": order["id"], "supplier_ref": "DN-91", "accepted_lines": [line]}
    await api.refuse("POST", "/goods-receipts", 409, "PO_NOT_APPROVED", "buyer", body)
    await api.post(f"/purchase-orders/{order['id']}/submit", "buyer")
    r = await api.raw("POST", f"/purchase-orders/{order['id']}/approve", "buyer", json={})
    assert r.status_code == 409 and r.json()["code"] == "SEPARATION_OF_DUTIES"


async def test_ac_092_partial_delivery_leaves_the_rest_outstanding(api):
    order = await order_beans(api, 10)
    await receive(api, order, 6, "DN-92")
    line = (await api.get(f"/purchase-orders/{order['id']}"))["ordered_lines"][0]
    assert (line["packs_received"], line["packs_outstanding"]) == (6, 4)


async def test_ac_093_receipt_is_valued_by_accepted_packs(api):
    before = await api.stock("ING-BEANS")
    receipt = await receive(api, await order_beans(api, 2), 2, "DN-93")
    assert float(receipt["total"]) == 24 and await api.stock("ING-BEANS") - before == 2000


async def test_ac_094_delivery_note_counts_once(api):
    order = await order_beans(api, 4)
    await receive(api, order, 2, "DN-94")
    before = await api.stock("ING-BEANS")
    beans = await api.ingredient("ING-BEANS")
    await api.refuse("POST", "/goods-receipts", 409, "DUPLICATE_DELIVERY_REF", "buyer", {
        "purchase_id": order["id"], "supplier_ref": "DN-94", "accepted_lines": [{"ingredient_id": beans["id"], "packs_accepted": 2, "unit_price": 12}]})
    assert await api.stock("ING-BEANS") == before


async def _transfer(api):
    beans = await api.ingredient("ING-BEANS")
    origin, target = await api.location("PP01-STORE"), await _sr01_store(api)
    await new_lot(api, "ING-BEANS", "STORE-BAG", 2000)
    transfer = await api.post("/transfers", "admin", {"from_id": origin["id"], "to_id": target, "lines": [{"ingredient_id": beans["id"], "quantity": 1000}]})
    return await api.post(f"/transfers/{transfer['id']}/dispatch"), beans


async def _sr01_store(api):
    rows = await api.get("/locations?page_size=200", outlet=await api.outlet_id("SR01"))
    return next(x["id"] for x in rows if x["location_code"] == "SR01-STORE")


async def test_ac_095_dispatched_stock_sits_in_transit(api):
    await _transfer(api)
    assert await _balance(api, "ING-BEANS", "PP01-STORE") == 2000 - 1000
    assert await _balance(api, "ING-BEANS", "PP01-TRANSIT") == 1000


async def test_ac_096_short_receipt_stays_open_as_a_difference(api):
    transfer, beans = await _transfer(api)
    sr01 = await api.outlet_id("SR01")
    got = await api.post(f"/transfers/{transfer['id']}/receive", body={"received_lines": [{"ingredient_id": beans["id"], "received_qty": 950}]}, outlet=sr01)
    assert got["status"] == "disputed"
    assert "50" in str(got["discrepancy_summary"])
    assert await _balance(api, "ING-BEANS", "PP01-TRANSIT") == 50
    r = await api.raw("POST", f"/transfers/{transfer['id']}/receive", outlet=sr01, json={})
    assert r.status_code == 422 and r.json()["code"] == "REASON_REQUIRED"


# ── M12 waste and counts ────────────────────────────────────────────────────

async def test_ac_097_discarded_latte_is_not_issued_twice(api):
    _, ticket = await sent_latte(api)
    await start(api, ticket)
    before = await api.stock("ING-BEANS")
    item = ticket["items"][0]["id"]
    usage = next(u for u in await api.get("/usage-events?page_size=200", "chef") if u["ticket_item_id"] == item and float(u["quantity"]) == 18)
    waste = await api.post("/waste/record", "stock", {
        "lot_id": usage["lot_id"], "quantity": 18, "unit_code": "g", "reason_code": "DROPPED", "already_issued": True, "ticket_item_id": item})
    assert waste["already_issued"] is True and float(waste["cost_amount"]) > 0
    assert await api.stock("ING-BEANS") == before


async def test_ac_098_spoilage_needs_a_reason_and_unit(api):
    lot = (await lots_of(api, "ING-DAIRY"))[0]
    before = await api.stock("ING-DAIRY")
    for body in ({"unit_code": "ml"}, {"reason_code": "SPILL"}):
        await api.refuse("POST", "/waste/record", 422, "REASON_AND_UNIT_REQUIRED", "stock", {"lot_id": lot["id"], "quantity": 50, **body})
    assert await api.stock("ING-DAIRY") == before


async def count_beans(api, counted=None):
    """A frozen count of the bar bin, optionally with the observed beans."""
    place = await api.location("PP01-BAR-BIN")
    count = await api.post("/counts", "stock", {"location_id": place["id"], "scope_code": "BAR"})
    await api.post(f"/counts/{count['id']}/freeze", "stock")
    if counted is None:
        return count, None
    beans = await api.ingredient("ING-BEANS")
    line = await api.post("/count-lines/record", "chef", {"count_id": count["id"], "ingredient_id": beans["id"], "counted_qty": counted, "unit_code": "g"})
    return count, line


async def _review_line(api, line):
    return next(x for x in await api.get("/count-lines?page_size=200", "supervisor") if x["id"] == line["id"])


async def test_ac_099_later_delivery_is_not_in_the_snapshot(api):
    book = await _balance(api, "ING-BEANS", "PP01-BAR-BIN")
    count, _ = await count_beans(api)
    await new_lot(api, "ING-BEANS", "STORE-BAG", 1000)
    source, target = await api.location("PP01-STORE"), await api.location("PP01-BAR-BIN")
    ingredient = await api.ingredient("ING-BEANS")
    move = await api.post("/transfers", body={"from_id": source["id"], "to_id": target["id"], "lines": [{"ingredient_id": ingredient["id"], "quantity": 100}]})
    await api.post(f"/transfers/{move['id']}/dispatch")
    await api.post(f"/transfers/{move['id']}/receive")
    assert await _balance(api, "ING-BEANS", "PP01-BAR-BIN") == book + 100
    beans = await api.ingredient("ING-BEANS")
    line = await api.post("/count-lines/record", "chef", {"count_id": count["id"], "ingredient_id": beans["id"], "counted_qty": book, "unit_code": "g"})
    assert float((await _review_line(api, line))["variance_qty"]) == 0


async def test_ac_100_blind_counter_sees_no_expected_quantity(api):
    count, _ = await count_beans(api)
    seen = await api.get(f"/counts/{count['id']}", "barista")
    assert not seen.get("snapshot_balances") and "expected" not in str({k: v for k, v in seen.items() if v}).lower()


async def test_ac_101_variance_is_observed_less_expected(api):
    _, line = await count_beans(api, 1945)
    shown = await _review_line(api, line)
    assert (float(shown["expected_qty"]), float(shown["variance_qty"])) == (1955, -10)


async def test_ac_102_recount_is_a_second_pass(api):
    count, line = await count_beans(api, 1945)
    await api.post(f"/count-lines/{line['id']}/recount", "stock", {"counted_qty": 1950, "unit_code": "g"})
    rows = [x for x in await api.get("/count-lines?page_size=200", "supervisor") if x["count_id"] == count["id"]]
    assert sorted((x["pass_no"], float(x["counted_qty"])) for x in rows) == [(1, 1945), (2, 1950)]


async def test_ac_103_requester_cannot_approve_the_correction(api):
    _, line = await count_beans(api, 1945)
    fix = await api.post("/adjustments", "stock", {"line_id": line["id"], "reason_code": "COUNT_VARIANCE"})
    r = await api.raw("POST", f"/adjustments/{fix['id']}/approve", "stock", json={})
    assert r.status_code in (403, 409)
    assert (await api.post(f"/adjustments/{fix['id']}/approve", "supervisor"))["status"] == "approved"


async def test_ac_104_correction_posts_once(api):
    _, line = await count_beans(api, 1945)
    fix = await api.post("/adjustments", "stock", {"line_id": line["id"], "reason_code": "COUNT_VARIANCE"})
    await api.post(f"/adjustments/{fix['id']}/approve", "supervisor")
    for _ in range(2):
        await api.raw("POST", f"/adjustments/{fix['id']}/post", "stock", json={})
    assert await api.stock("ING-BEANS") == 1945


async def test_stock_drift_is_reported(api):
    """NFR: a lot whose balance differs from its movements raises an alert."""
    from app.services.housekeeping import check_stock_drift

    await new_lot(api, "ING-BEANS", "GHOST", 77)
    async with api.sessions() as db:
        assert await check_stock_drift(db, datetime.now(timezone.utc)) >= 1
