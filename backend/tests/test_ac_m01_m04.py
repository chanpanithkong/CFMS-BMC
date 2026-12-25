"""Acceptance criteria AC-001 to AC-034: outlets and staff, menu, prices, tables. One test per criterion."""
import asyncio
from datetime import datetime, timedelta, timezone

import pyotp
from sqlalchemy import select

from app.core.deps import grant_is_effective
from app.models.iam_mnu_prc import Grant, Offer
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent
from app.services.common import compute_trading_date

LATTE = ("MNU-LATTE", "LRG", ("DAIRY_MILK",))


def iso(delta: timedelta = timedelta()) -> str:
    return (datetime.now(timezone.utc) + delta).isoformat()


async def two_lattes(api, options=("DAIRY_MILK",)):
    order = await api.open_order()
    await api.add(order, "MNU-LATTE", "LRG", options, qty=2)
    return order


# ── M01 outlets, terminals, staff ───────────────────────────────────────────

async def test_ac_001_sale_before_cutoff_belongs_to_previous_day():
    at_0130 = datetime(2026, 3, 10, 18, 30, tzinfo=timezone.utc)  # 01:30 on 11 March in Phnom Penh
    assert compute_trading_date(at_0130, "Asia/Phnom_Penh", "04:00").isoformat() == "2026-03-10"
    assert compute_trading_date(at_0130 + timedelta(hours=2, minutes=30), "Asia/Phnom_Penh", "04:00").isoformat() == "2026-03-11"


async def test_ac_002_renaming_outlet_keeps_issued_receipt(api):
    order = await api.sandwich_order()
    receipt = (await api.pay(order))["receipt"]
    name = receipt["snapshot"]["outlet_name"]
    outlet = await api.outlet_id("PP01")
    await api.patch(f"/outlets/{outlet}", body={"name": "Renamed Branch"})
    after = await api.get(f"/receipts/{receipt['id']}")
    assert after["snapshot"]["outlet_name"] == name != "Renamed Branch"


async def test_ac_003_terminal_cannot_open_drawer_at_other_outlet(api):
    sr01 = await api.outlet_id("SR01")
    terminal = (await api.get("/terminals"))[0]
    await api.refuse("POST", "/shifts/start", 403, "TERMINAL_OUTLET_MISMATCH", outlet=sr01,
                     body={"terminal_id": terminal["id"], "outlet_id": sr01, "currency": "USD", "float_amount": 50})


async def test_ac_004_revoked_terminal_is_refused(api):
    term = await api.post("/terminals", body={"outlet_id": await api.outlet_id("PP01"), "terminal_code": "PP01-OLD", "name": "Old"})
    head = {"X-Terminal-Id": term["id"]}
    assert (await api.raw("GET", "/orders", headers=head)).status_code == 200
    await api.post(f"/terminals/{term['id']}/revoke", body={"reason": "Retired"})
    assert (await api.raw("GET", "/orders", headers=head)).status_code == 403


async def test_ac_005_suspension_ends_every_session(api):
    first = await api.login("cashier")
    second = await api.login("cashier")
    user = next(u for u in await api.get("/users") if u["login_name"] == "cashier")
    await api.post(f"/users/{user['id']}/disable", body={"reason": "Suspended"})
    for session in (first, second):
        r = await api.client.get("/api/v1/orders", headers={"Authorization": f"Bearer {session['access_token']}"})
        assert r.status_code == 401


async def test_ac_006_password_only_session_cannot_change_permissions(api):
    setup = await api.post("/auth/2fa/setup")
    await api.post("/auth/2fa/enable", body={"code": pyotp.TOTP(setup["secret"]).now()})
    await api.login("admin", allow_password_only=True)
    r = await api.raw("POST", "/grants", json={"user_id": api.logins["admin"]["user"]["id"], "outlet_id": api.outlet, "role_code": "WAIT"})
    assert r.status_code == 403 and r.json()["code"] == "MFA_REQUIRED"


async def test_ac_007_barista_cannot_read_other_outlet_payments(api):
    sr01 = await api.outlet_id("SR01")
    assert (await api.raw("GET", "/tenders", "barista", outlet=sr01)).status_code == 403
    assert (await api.raw("GET", "/tenders", "barista")).status_code == 403


async def test_ac_008_cover_ends_at_the_exact_instant():
    end = datetime(2026, 3, 10, 11, 0, tzinfo=timezone.utc)
    cover = Grant(active=True, valid_from=end - timedelta(hours=8), valid_until=end)


    assert grant_is_effective(cover, end - timedelta(seconds=1))
    assert not grant_is_effective(cover, end)


# ── M02 menu ────────────────────────────────────────────────────────────────

async def test_ac_009_menu_item_is_bilingual_under_one_id(api):
    latte = await api.item("MNU-LATTE")
    row = await api.get(f"/menu-items/{latte['id']}")
    assert row["label_en"] and row["label_km"] and row["label_en"] != row["label_km"] and row["station_id"]
    half = await api.post("/menu-items", "menu", {"sku": "MNU-X", "category": "Food", "label_en": "Soup", "label_km": "ស៊ុប", "station_id": row["station_id"]})
    await api.refuse("PATCH", f"/menu-items/{half['id']}", 422, "BILINGUAL_LABELS_REQUIRED", "menu", {"label_km": ""})


async def test_ac_010_retired_item_leaves_new_orders_but_not_receipts(api):
    order = await api.sandwich_order()
    receipt = (await api.pay(order))["receipt"]
    item = await api.item("MNU-SAND")
    variant = await api.variant("MNU-SAND")
    await api.post(f"/menu-items/{item['id']}/retire", "menu")
    assert "MNU-SAND" not in [i["sku"] for i in await api.get("/menu/catalog?channel=takeaway")]
    fresh = await api.open_order()
    r = await api.raw("POST", "/order-lines/add", "cashier", json={"order_id": fresh["id"], "variant_id": variant["id"], "quantity": 1})
    assert r.status_code == 409
    assert "Sandwich" in str((await api.get(f"/receipts/{receipt['id']}"))["snapshot"]["lines"])


async def test_ac_011_size_decides_price_and_recipe(api):
    order = await api.open_order()
    line = await api.add(order, *LATTE)
    assert float(line["unit_price"]) == 3.0
    recipe = await api.get(f"/recipes/{line['recipe_id']}")
    assert recipe["name"].startswith("Large Iced Latte")


async def test_ac_012_sold_out_size_leaves_the_other(api):
    large, regular = await api.variant("MNU-LATTE", "LRG"), await api.variant("MNU-LATTE", "REG")
    await api.post(f"/variants/{large['id']}/activate", "menu", {"available": False})
    order = await api.open_order()
    milk = (await api.option("MNU-LATTE", "DAIRY_MILK"))["id"]
    body = {"order_id": order["id"], "quantity": 1, "option_ids": [milk]}
    assert (await api.raw("POST", "/order-lines/add", "cashier", json={**body, "variant_id": large["id"]})).status_code == 409
    assert float((await api.post("/order-lines/add", "cashier", {**body, "variant_id": regular["id"]}))["unit_price"]) == 2.5


async def test_ac_013_required_choice_rejects_none_and_two(api):
    order = await api.open_order()
    variant = await api.variant("MNU-LATTE", "LRG")
    two = [(await api.option("MNU-LATTE", c))["id"] for c in ("DAIRY_MILK", "OAT_MILK")]
    for chosen in ([], two):
        await api.refuse("POST", "/order-lines/add", 422, "MODIFIER_CARDINALITY_VIOLATION", "cashier",
                         {"order_id": order["id"], "variant_id": variant["id"], "quantity": 1, "option_ids": chosen})


async def test_ac_014_milk_group_comes_before_extras(api):
    groups = (await api.item("MNU-LATTE"))["modifier_groups"]
    assert groups[0]["min_choices"] == 1 and groups[1]["min_choices"] == 0
    assert [g["sort_order"] for g in groups] == sorted(g["sort_order"] for g in groups)


async def _prepare(api, *options, qty=1):
    """One latte with the options, paid, sent and started; returns what it took from stock and the paid check."""
    order = await api.open_order()
    await api.add(order, "MNU-LATTE", "LRG", options, qty=qty)
    check = await api.pay(order)
    await api.send(order)
    before = {s: await api.stock(s) for s in ("ING-BEANS", "ING-DAIRY", "ING-OAT")}
    ticket = await api.ticket(order, "BAR")
    for item in ticket["items"]:
        await api.post(f"/ticket-items/{item['id']}/start", "barista")
    return {s: round(before[s] - await api.stock(s), 4) for s in before}, check


async def test_ac_015_extra_shot_adds_price_and_coffee(api):
    used, check = await _prepare(api, "DAIRY_MILK", "EXTRA_SHOT")
    assert float(check["total"]) == 3.5
    assert used["ING-BEANS"] == 27


async def test_ac_016_oat_replaces_dairy(api):
    used, _ = await _prepare(api, "OAT_MILK")
    assert used["ING-DAIRY"] == 0 and used["ING-OAT"] == 180


async def test_ac_017_item_outside_its_hours_cannot_be_ordered(api):
    from zoneinfo import ZoneInfo

    local = datetime.now(ZoneInfo("Asia/Phnom_Penh"))
    item, variant = await api.item("MNU-SAND"), await api.variant("MNU-SAND")
    start, end = (local - timedelta(hours=2)).strftime("%H:%M"), (local - timedelta(minutes=5)).strftime("%H:%M")
    await api.patch(f"/menu-items/{item['id']}", "menu", {"availability": {"start_time": start, "end_time": end}})
    assert "MNU-SAND" not in [i["sku"] for i in await api.get("/menu/catalog?channel=takeaway")]
    order = await api.open_order()
    r = await api.raw("POST", "/order-lines/add", "cashier", json={"order_id": order["id"], "variant_id": variant["id"], "quantity": 1})
    assert r.status_code == 422 and r.json()["code"] == "SCHEDULE_WINDOW_CLOSED"


async def test_ac_018_combo_is_one_charge_and_two_station_items(api):
    order = await api.open_order()
    await api.add(order, "MNU-COMBO-01")
    assert float((await api.check(order))["total"]) == 7.0
    await api.pay(order)
    await api.send(order)
    bread, beans = await api.stock("ING-BREAD"), await api.stock("ING-BEANS")
    for station, who in (("BAR", "barista"), ("KITCHEN", "chef")):
        items = (await api.ticket(order, station))["items"]
        assert len(items) == 1
        await api.post(f"/ticket-items/{items[0]['id']}/start")
    assert bread - await api.stock("ING-BREAD") == 1
    assert beans - await api.stock("ING-BEANS") == 18


# ── M03 prices ──────────────────────────────────────────────────────────────

async def _book(api, variant, **extra):
    return await api.post("/price-books", "menu", {
        "name": "Test book", "currency": "USD", "priority": 50, "valid_from": iso(timedelta(days=-1)), "prices": {variant["id"]: "9.00"}, **extra})


async def test_ac_019_delivery_price_does_not_reach_the_dining_room(api):
    latte = await api.variant("MNU-LATTE", "LRG")
    book = await _book(api, latte, channel="delivery")
    await api.post(f"/price-books/{book['id']}/publish", "menu")
    _, dine_in = await api.dine_in("T02")
    assert float((await api.add(dine_in, *LATTE, who="server"))["unit_price"]) == 3.0
    delivery = await api.open_order("delivery")
    assert float((await api.add(delivery, *LATTE))["unit_price"]) == 9.0


async def test_ac_020_overlapping_books_with_same_priority_are_refused(api):
    latte = await api.variant("MNU-LATTE", "LRG")
    first = await _book(api, latte, channel="takeaway")
    second = await _book(api, latte, channel="takeaway")
    await api.post(f"/price-books/{first['id']}/publish", "menu")
    r = await api.raw("POST", f"/price-books/{second['id']}/publish", "menu", json={})
    assert r.status_code == 409, r.text


async def test_ac_021_two_drinks_earn_one_dollar_once(api):
    check = await api.check(await two_lattes(api))
    assert (float(check["discount"]), float(check["total"])) == (1.0, 5.0)


async def test_ac_022_offer_is_over_at_its_end_instant(api):
    order = await two_lattes(api)
    async with api.sessions() as db:
        offer = (await db.execute(select(Offer).where(Offer.code == "PROMO-2DRINK"))).scalar_one()
        offer.ends_at = datetime.now(timezone.utc)
        await db.commit()
    assert float((await api.check(order))["discount"]) == 0


async def _ten_dollar_order(api):
    """USD 10 of food: one line priced USD 10 by a high-priority book."""
    sandwich = await api.variant("MNU-SAND")
    book = await _book(api, sandwich, channel="takeaway", prices={sandwich["id"]: "10.00"})
    await api.post(f"/price-books/{book['id']}/publish", "menu")
    return await api.sandwich_order()


async def _charge(api, **body):
    charge = await api.post("/charges", "menu", {"name": "Test charge", "basis": "discounted_subtotal", **body})
    await api.post(f"/charges/{charge['id']}/publish", "menu")


async def test_ac_023_service_charge_on_discounted_base(api):
    order = await _ten_dollar_order(api)
    await _charge(api, charge_type="service", rate=0.05, tax_mode="exclusive")
    check = await api.check(order)
    assert (float(check["service"]), float(check["total"])) == (0.5, 10.5)


async def test_ac_024_inclusive_tax_is_extracted(api):
    sandwich = await api.variant("MNU-SAND")
    book = await _book(api, sandwich, channel="takeaway", prices={sandwich["id"]: "11.00"})
    await api.post(f"/price-books/{book['id']}/publish", "menu")
    await _charge(api, charge_type="tax", rate=0.10, tax_mode="inclusive")
    check = await api.check(await api.sandwich_order())
    assert (float(check["total"]), float(check["tax"])) == (11.0, 1.0)


async def test_ac_025_discount_above_ceiling_waits_for_someone_else(api):
    order = await api.open_order()
    line = await api.add(order, *LATTE)
    ask = await api.post("/overrides", "cashier", {"line_id": line["id"], "override_type": "discount", "amount": 2, "reason": "Late order"})
    assert ask["status"] == "pending"
    assert float((await api.check(order))["discount"]) == 0
    assert (await api.raw("POST", f"/overrides/{ask['id']}/approve", "cashier", json={})).status_code == 403
    assert (await api.post(f"/overrides/{ask['id']}/approve", "supervisor"))["status"] == "approved"
    assert float((await api.check(order))["discount"]) == 2


async def test_ac_026_override_keeps_before_after_and_author(api):
    order = await api.open_order()
    line = await api.add(order, *LATTE)
    ask = await api.post("/overrides", "cashier", {"line_id": line["id"], "override_type": "discount", "amount": 1, "reason": "Small spill"})
    assert (float(ask["before_amount"]), float(ask["after_amount"]), float(ask["amount"])) == (3.0, 2.0, 1.0)
    assert ask["requested_by"] == api.logins["cashier"]["user"]["id"]


# ── M04 floor ───────────────────────────────────────────────────────────────

async def test_ac_027_area_filter_shows_only_its_tables(api):
    terrace = next(a for a in await api.get("/areas") if "Terrace" in a["name"] or "Garden" in a["name"])
    tables = await api.get(f"/dining-tables?area_id={terrace['id']}")
    everything = await api.get("/dining-tables")
    assert tables and {t["area_id"] for t in tables} == {terrace["id"]} and len(tables) < len(everything)


async def test_ac_028_closed_area_stays_on_past_visits(api):
    area = await api.post("/areas", body={"name": "Old Terrace", "display_order": 9})
    table = await api.post("/dining-tables", body={"area_id": area["id"], "label": "X1", "seats": 2})
    session = await api.post(f"/dining-tables/{table['id']}/seat", "server", {"guests": 2})
    await api.refuse("PATCH", f"/areas/{area['id']}", 409, "AREA_NOT_EMPTY", body={"active": False})
    await api.post(f"/dining-tables/{table['id']}/release", "server")
    await api.patch(f"/areas/{area['id']}", body={"active": False})
    assert (await api.get(f"/table-sessions/{session['id']}"))["origin_area_id"] == area["id"]


async def test_ac_029_two_devices_open_one_session(api):
    table = await api.table("T02")
    await api.login("server")
    calls = [api.raw("POST", f"/dining-tables/{table['id']}/seat", "server", json={"guests": 2}) for _ in range(2)]
    replies = await asyncio.gather(*calls)
    assert any(r.status_code in (200, 201) for r in replies)
    rows = [s for s in await api.get("/table-sessions?page_size=200") if s["table_id"] == table["id"] and s["status"] == "open"]
    assert len(rows) == 1


async def test_ac_030_too_many_guests_needs_acknowledgement(api):
    table = await api.table("T02")
    r = await api.raw("POST", f"/dining-tables/{table['id']}/seat", "server", json={"guests": 5})
    assert r.status_code == 409, r.text
    session = await api.post(f"/dining-tables/{table['id']}/seat", "server", {"guests": 5, "acknowledge_over_capacity": True})
    assert session["capacity_warning_ack"] is True


async def test_ac_031_moving_a_party_sends_nothing_again(api):
    session, order = await api.dine_in("T02")
    await api.add(order, *LATTE, who="server")
    before = await api.send(order, "server")
    target = await api.table("T03")
    await api.post(f"/table-sessions/{session['id']}/move", "server", {"target_table_id": target["id"]})
    after = await api.get(f"/orders/{order['id']}")
    assert [t["id"] for t in after["tickets"]] == [t["id"] for t in before["tickets"]] and len(after["lines"]) == 1


async def test_ac_032_merge_keeps_both_origins(api):
    one, _ = await api.dine_in("T02")
    two, _ = await api.dine_in("T03")
    merged = await api.post(f"/table-sessions/{one['id']}/merge", "server", {"source_session_id": two["id"]})
    assert two["id"] in merged["merged_session_ids"] and merged["id"] == one["id"]
    assert (await api.get(f"/table-sessions/{two['id']}"))["status"] == "merged"


async def _seated_pair(api):
    session, order = await api.dine_in("T02")
    line = await api.add(order, *LATTE, qty=2, who="server")
    seat1 = await api.post("/seat-allocations", "server", {"session_id": session["id"], "line_id": line["id"], "seat_no": 1, "quantity": 2})
    return session, order, line, seat1


async def test_ac_033_one_of_two_drinks_moves_to_seat_two(api):
    session, _, line, seat1 = await _seated_pair(api)
    await api.post(f"/seat-allocations/{seat1['id']}/assign", "server", {"seat_no": 2, "quantity": 1})
    rows = [a for a in await api.get("/seat-allocations?page_size=200") if a["line_id"] == line["id"]]
    assert sorted((a["seat_no"], float(a["quantity"])) for a in rows) == [(1, 1.0), (2, 1.0)]


async def test_ac_034_split_by_seat_waits_for_shared_items(api):
    session, order, line, seat1 = await _seated_pair(api)
    await api.post(f"/seat-allocations/{seat1['id']}/assign", "server", {"seat_no": 2, "quantity": 1})
    cake = await api.add(order, "MNU-CAKE", who="server")
    r = await api.raw("POST", f"/checks/{order['check']['id']}/split", "server", json={"split_method": "by_seat"})
    assert r.status_code == 409, r.text
    await api.post("/seat-allocations", "server", {"session_id": session["id"], "line_id": cake["id"], "seat_no": 1, "quantity": 1})
    split = await api.post(f"/checks/{order['check']['id']}/split", "server", {"split_method": "by_seat"})
    assert len(split["children"]) == 2


async def test_price_change_is_audited(api):
    """FR-131 on the price side: the audit trail holds who changed what."""
    latte = await api.variant("MNU-LATTE", "LRG")
    await api.patch(f"/variants/{latte['id']}", "menu", {"price": 3.25})
    async with api.sessions() as db:
        rows = (await db.execute(select(AuditEvent).where(AuditEvent.source_ref == latte["id"]))).scalars().all()
    assert any("3.25" in str(r.before_after) and r.actor_ref == "menu" for r in rows)
