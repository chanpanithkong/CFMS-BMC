"""Acceptance criteria AC-105 to AC-136: customers, delivery, finance, reports and imports. One test per criterion."""
import asyncio
from datetime import datetime, timezone
import io
from uuid import UUID

from openpyxl import load_workbook
import pytest
from sqlalchemy import select

from app.models.bil_pay_fin import CashEntry, Journal
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent, Customer, DeviceJob, PointEvent, UsageEvent
from app.services.common import compute_trading_date


async def rows(api, model, *criteria):
    async with api.sessions() as db:
        return (await db.execute(select(model).where(*criteria).execution_options(all_outlets=True))).scalars().all()


async def sell(api, amount=10, **body):
    """A settled takeaway order of the given food value."""
    size = await api.variant("MNU-SAND")
    if not getattr(api, "priced", False):
        book = await api.post("/price-books", "menu", {
            "name": "Fixture", "channel": "takeaway", "currency": "USD", "priority": 90, "valid_from": "2026-01-01T00:00:00+00:00", "prices": {size["id"]: str(amount)}})
        await api.post(f"/price-books/{book['id']}/publish", "menu")
        api.priced = True
    order = await api.sandwich_order(**body)
    return order, await api.pay(order)


async def customer(api, no="CUST-0001"):
    async with api.sessions() as db:
        found = (await db.execute(select(Customer).where(Customer.customer_no == no))).scalar_one()
        return str(found.id), found.points_balance


async def points_for(api, check):
    return [p for p in await rows(api, PointEvent) if str(p.check_id) == check["id"]]


async def refund(api, check, amount):
    ask = await api.post("/refunds", "cashier", {"tender_id": check["tenders"][0]["id"], "amount": amount, "reason": "Cold food"})
    await api.post(f"/refunds/{ask['id']}/approve", "supervisor")
    return await api.post(f"/refunds/{ask['id']}/submit", "cashier")


# ── M13 customers ───────────────────────────────────────────────────────────

async def test_ac_105_anonymous_sale(api):
    order, check = await sell(api)
    assert check["status"] == "settled" and not order["customer_id"]


async def test_ac_106_same_phone_is_flagged_not_merged(api):
    one = await api.post("/customers/register", "cashier", {"name": "Dara", "phone": "+855 12 555 001"})
    two = await api.post("/customers/register", "cashier", {"name": "Dara S.", "phone": "+855 12 555 001"})
    assert two["duplicate_review_required"] is True and two["id"] != one["id"]
    assert not two["merged_to"] and two["points_balance"] == 0


async def test_ac_107_ten_dollars_earn_ten_points(api):
    member, before = await customer(api)
    _, check = await sell(api, customer_id=member)
    assert [float(p.points) for p in await points_for(api, check)] == [10]
    assert (await customer(api))[1] - before == 10


async def test_ac_108_service_charge_earns_nothing(api):
    charge = await api.post("/charges", "menu", {"name": "Service", "charge_type": "service", "basis": "discounted_subtotal", "rate": 0.05, "tax_mode": "exclusive"})
    await api.post(f"/charges/{charge['id']}/publish", "menu")
    member, _ = await customer(api)
    _, check = await sell(api, customer_id=member)
    assert float(check["total"]) == 10.5
    assert [float(p.points) for p in await points_for(api, check)] == [10]


async def test_ac_109_second_award_changes_nothing(api):
    member, _ = await customer(api)
    _, check = await sell(api, customer_id=member)
    await api.raw("POST", f"/point-events/{check['id']}/award", "cashier", json={"customer_id": member})
    assert sum(float(p.points) for p in await points_for(api, check)) == 10


async def test_ac_110_partial_refund_takes_points_back(api):
    member, _ = await customer(api)
    _, check = await sell(api, customer_id=member)
    await refund(api, check, 4)
    assert sorted(float(p.points) for p in await points_for(api, check)) == [-4, 10]


async def _consent(api, member, purpose):
    return await api.post("/consents", "supervisor", {"customer_id": member, "purpose": purpose, "channel": "sms", "allowed": True})


async def _may_send(api, member, purpose):
    return (await api.post("/consents/check-dispatch", "cashier", {"customer_id": member, "purpose": purpose, "channel": "sms"}))["dispatch_permitted"]


async def test_ac_111_marketing_opt_out_keeps_pickup_notice(api):
    member = (await api.post("/customers/register", "cashier", {"name": "Lina", "phone": "+855 12 555 002"}))["id"]
    await _consent(api, member, "pickup_notice")
    promo = await _consent(api, member, "promotional")
    await api.post(f"/consents/{promo['id']}/withdraw", "cashier")
    assert await _may_send(api, member, "pickup_notice") is True


async def test_ac_112_permission_is_checked_when_sending(api):
    member = (await api.post("/customers/register", "cashier", {"name": "Lina", "phone": "+855 12 555 003"}))["id"]
    promo = await _consent(api, member, "promotional")
    assert await _may_send(api, member, "promotional") is True
    await api.post(f"/consents/{promo['id']}/withdraw", "cashier")
    assert await _may_send(api, member, "promotional") is False


# ── M14 delivery ────────────────────────────────────────────────────────────

def partner_order(ref, sku="MNU-SAND", total=4.5):
    return {"partner_code": "GrabFood", "external_ref": ref, "items": [{"sku": sku, "quantity": 1}], "total": total}


async def test_ac_113_same_partner_order_arrives_once(api):
    first = await api.post("/channel-orders", "server", partner_order("EXT17"))
    again = await api.post("/channel-orders", "server", partner_order("EXT17"))
    assert first["id"] == again["id"] and first["order_id"] == again["order_id"] is not None


async def test_ac_114_unknown_item_goes_to_review(api):
    held = await api.post("/channel-orders", "server", partner_order("EXT-114", "NO-SUCH"))
    assert held["status"] == "review_required" and "NO-SUCH" in str(held["review_notes"])
    await api.refuse("POST", f"/channel-orders/{held['id']}/accept", 409, "UNMAPPED_CHANNEL_ITEMS", "cashier")
    good = await api.post("/channel-orders", "server", partner_order("EXT-114B"))
    accepted = await api.post(f"/channel-orders/{good['id']}/accept", "cashier")
    assert len((await api.get(f"/orders/{accepted['order_id']}"))["tickets"]) == 1
    wrong_total = await api.post("/channel-orders", "server", partner_order("EXT-114C", total=1))
    assert wrong_total["status"] == "review_required"


async def _prepared(api):
    order = await api.sandwich_order()
    await api.pay(order)
    await api.send(order)
    for item in (await api.ticket(order, "KITCHEN"))["items"]:
        await api.post(f"/ticket-items/{item['id']}/start")
        await api.post(f"/ticket-items/{item['id']}/finish")
    entry = next((p for p in await api.get("/pickup-queue?page_size=200") if p["order_id"] == order["id"]), None)
    entry = entry or await api.post("/pickup-queue", "cashier", {"order_id": order["id"], "counter_label": "Counter 1"})
    if entry["state"] == "preparing":
        entry = await api.post(f"/pickup-queue/{entry['id']}/announce", "cashier")
    return order, entry


async def _board(api):
    return (await api.client.get("/api/v1/pickup-queue/public?outlet_code=PP01")).json()["data"]


async def test_ac_115_public_board_has_no_guest_details(api):
    _, entry = await _prepared(api)
    shown = next(x for x in (await _board(api))["ready"] if x["public_code"] == entry["public_code"])
    assert set(shown) == {"public_code", "counter", "state"}


async def test_ac_116_collected_order_leaves_the_board(api):
    _, entry = await _prepared(api)
    await api.post(f"/pickup-queue/{entry['id']}/collect", "cashier")
    board = await _board(api)
    assert entry["public_code"] not in [x["public_code"] for x in board["ready"] + board["preparing"]]


async def _dispatch(api):
    order = await api.sandwich_order(channel="delivery")
    await api.pay(order)
    await api.send(order)
    for item in (await api.ticket(order, "KITCHEN"))["items"]:
        await api.post(f"/ticket-items/{item['id']}/start")
        await api.post(f"/ticket-items/{item['id']}/finish")
    return order, await api.post("/dispatches", "server", {"order_id": order["id"], "delivery_address": "St. 63", "recipient_phone": "+855 12 000 111"})


async def test_ac_117_handover_to_courier_is_not_delivery(api):
    _, trip = await _dispatch(api)
    out = await api.post(f"/dispatches/{trip['id']}/release", "cashier", {"courier_ref": "Rider 7"})
    assert out["status"] == "dispatched" and not out["delivered_at"]
    await api.refuse("POST", f"/dispatches/{trip['id']}/complete", 422, "PROOF_REQUIRED", "cashier")
    done = await api.post(f"/dispatches/{trip['id']}/complete", "cashier", {"proof_ref": "PHOTO-1"})
    assert done["status"] == "delivered" and done["delivered_at"]


async def test_ac_118_kitchen_sees_no_address_or_phone(api):
    order, _ = await _dispatch(api)
    for path in (f"/orders/{order['id']}", "/tickets?page_size=200", "/orders?page_size=200"):
        seen = (await api.raw("GET", path, "barista")).text
        assert "St. 63" not in seen and "000 111" not in seen, path


async def _settlement(api, ref):
    channel = await api.post("/channel-orders", "server", partner_order(ref))
    await api.post(f"/channel-orders/{channel['id']}/accept", "cashier")
    return await api.post("/partner-settlements", body={"channel_order_id": channel["id"], "gross": 20, "fee": 3})


async def test_ac_119_fee_is_kept_apart_from_gross(api):
    settled = await _settlement(api, "EXT-119")
    assert (float(settled["gross"]), float(settled["fee"]), float(settled["net"])) == (20, 3, 17)


async def test_ac_120_short_remittance_is_an_exception(api):
    settled = await _settlement(api, "EXT-120")
    short = await api.post(f"/partner-settlements/{settled['id']}/reconcile", body={"received": 16})
    assert short["status"] == "exception" and float(short["shortage"]) == 1


# ── M15 finance ─────────────────────────────────────────────────────────────

async def _open_usd_shift(api, who="cashier"):
    return next(s for s in await api.get("/shifts?status=open", who) if s["currency"] == "USD")


async def test_ac_121_one_open_drawer_per_till_and_currency(api):
    terminal = await api.post("/terminals", body={"outlet_id": await api.outlet_id("PP01"), "terminal_code": "PP01-T9", "name": "Till 9"})
    await api.login("cashier")
    body = {"terminal_id": terminal["id"], "currency": "USD", "float_amount": 50}
    replies = await asyncio.gather(*[api.raw("POST", "/shifts/start", "cashier", json=body) for _ in range(2)])
    assert any(r.status_code in (200, 201) for r in replies)
    mine = [s for s in await api.get("/shifts?page_size=200") if s["terminal_id"] == terminal["id"] and s["status"] == "open"]
    assert len(mine) == 1


async def test_ac_122_sale_after_midnight_stays_on_the_trading_day():
    assert compute_trading_date(datetime(2026, 7, 1, 18, 30, tzinfo=timezone.utc), "Asia/Phnom_Penh", "04:00").isoformat() == "2026-07-01"


async def _expected(api):
    shift = await _open_usd_shift(api)
    return float((await api.get(f"/shifts/{shift['id']}", "supervisor"))["expected_cash"])


async def _cash_and_qr(api):
    size = await api.variant("MNU-SAND")
    book = await api.post("/price-books", "menu", {
        "name": "Fixture", "channel": "takeaway", "currency": "USD", "priority": 90, "valid_from": "2026-01-01T00:00:00+00:00", "prices": {size["id"]: "10"}})
    await api.post(f"/price-books/{book['id']}/publish", "menu")
    check = await api.check(await api.sandwich_order())
    before = await _expected(api)
    await api.cash(check["id"], 4)
    after_cash = await _expected(api)
    await api.qr(check["id"], 6, "KHQR-FIN")
    await api.provider_event("KHQR-FIN", "ev-fin", 6)
    return check, before, after_cash, await _expected(api)


async def test_ac_123_cash_sale_raises_expected_cash(api):
    _, before, after_cash, _ = await _cash_and_qr(api)
    assert after_cash - before == 4


async def test_ac_124_qr_does_not_touch_the_drawer(api):
    _, _, after_cash, after_qr = await _cash_and_qr(api)
    assert after_qr == after_cash


async def _short_drawer(api):
    """A fresh USD 50 drawer with a USD 4 sale and a USD 2 payout."""
    shift = await _open_usd_shift(api)
    await api.post("/cash-entries/record", "cashier", {"shift_id": shift["id"], "reason_code": "payout", "signed_amount": -2})
    return shift, await _expected(api)


async def test_ac_125_difference_is_counted_less_expected(api):
    shift, expected = await _short_drawer(api)
    entries = await rows(api, CashEntry, CashEntry.shift_id == UUID(shift["id"]))
    assert expected == float(shift["float_amount"]) + sum(float(e.signed_amount) for e in entries if e.reason_code != "float")
    closing = await api.post("/closings", "finance", {"shift_id": shift["id"], "counted": expected - 1})
    assert float(closing["difference"]) == -1


async def test_ac_126_unexplained_shortage_blocks_closing(api):
    shift, expected = await _short_drawer(api)
    r = await api.raw("POST", f"/shifts/{shift['id']}/close", "cashier", json={"counted": expected - 1})
    assert r.status_code == 409, r.text
    assert (await api.get(f"/shifts/{shift['id']}"))["status"] != "closed"


async def test_ac_127_sale_journal_balances_by_currency(api):
    check, *_ = await _cash_and_qr(api)
    doc = (await api.get(f"/checks/{check['id']}"))["doc_no"]
    event = [j for j in await rows(api, Journal) if j.event_ref == f"SALE:{doc}"]
    totals = {j.account_code: float(j.debit) - float(j.credit) for j in event}
    assert totals == {"101": 4, "102": 6, "400": -10}, totals


async def test_ac_128_export_again_keeps_journal_ids(api):
    await sell(api)
    ids = {j["id"] for j in await api.get("/journals?page_size=200", "finance")}
    one = next(iter(ids))
    for _ in range(2):
        await api.post(f"/journals/{one}/export", "finance")
    assert {j["id"] for j in await api.get("/journals?page_size=200", "finance")} == ids


# ── M16 reports, audit, imports, printing ───────────────────────────────────

async def run_report(api, code, who="supervisor", **body):
    return await api.post("/report-runs/run", who, {"report_code": code, **body})


async def test_ac_129_viewer_cannot_report_on_another_outlet(api):
    sr01 = await api.outlet_id("SR01")
    r = await api.raw("POST", "/report-runs/run", "supervisor", json={"report_code": "RPT-01", "outlet_id": sr01})
    assert r.status_code == 403
    assert (await run_report(api, "RPT-01"))["snapshot"]["scoped_outlets"] == ["PP01"]


async def test_ac_130_saved_report_does_not_change(api):
    _, check = await sell(api)
    first = await run_report(api, "RPT-01")
    await refund(api, check, 4)
    second = await run_report(api, "RPT-01")
    assert (await api.get(f"/report-runs/{first['id']}", "supervisor"))["snapshot"]["rows"] == first["snapshot"]["rows"]
    assert second["snapshot"]["rows"] != first["snapshot"]["rows"]


async def test_ac_131_comp_audit_names_everyone(api):
    order = await api.open_order()
    line = await api.add(order, "MNU-LATTE", "LRG", ("DAIRY_MILK",))
    comp = await api.post("/overrides", "cashier", {"line_id": line["id"], "override_type": "comp", "reason": "Birthday"})
    await api.post(f"/overrides/{comp['id']}/approve", "supervisor")
    trail = str([(a.actor_ref, a.action_code, a.before_after) for a in await rows(api, AuditEvent) if comp["id"] in str((a.source_ref, a.before_after))])
    for expected in ("cashier", "supervisor", "Birthday", "3.0"):
        assert expected in trail, (expected, trail)


async def test_ac_132_audit_holds_no_secrets(api):
    await api.post("/users", body={"login_name": "newbie", "full_name": "New", "password": "Str0ng@Pass2026"})
    text = str([a.before_after for a in await rows(api, AuditEvent)])
    assert "Str0ng@Pass2026" not in text and "$2b$" not in text and "eyJ" not in text
    book = await api.raw("GET", "/reports/RPT-18/export?format=xlsx", "auditor")
    assert book.status_code == 200, book.text
    cells = str([[c.value for c in row] for row in load_workbook(io.BytesIO(book.content)).active.iter_rows()])
    assert "$2b$" not in cells and "eyJ" not in cells


async def stage(api, kind, data):
    batch = await api.post("/imports", body={"batch_type": kind, "rows": data})
    return await api.post(f"/imports/{batch['id']}/validate")


async def test_ac_133_missing_ingredient_blocks_the_batch(api):
    batch = await stage(api, "recipes", [{"variant_sku": "MNU-SAND", "size_code": "STD", "components": [{"ingredient_sku": "ING-NOPE", "quantity": 1, "unit_code": "g"}]}])
    assert batch["errors"] >= 1 and "ING-NOPE" in str(batch["validation_report"])
    await api.refuse("POST", f"/imports/{batch['id']}/commit", 409, "IMPORT_VALIDATION_FAILED")


async def test_ac_134_importing_again_adds_nothing(api):
    data = [{"sku": f"IMP-{n}", "category": "Tea", "label_en": f"Tea {n}", "label_km": f"តែ {n}", "price": 2} for n in range(10)]
    counts = []
    for _ in range(2):
        batch = await stage(api, "menu", data)
        await api.raw("POST", f"/imports/{batch['id']}/commit", json={})
        counts.append(len([i for i in await api.get("/menu-items?page_size=200") if i["sku"].startswith("IMP-")]))
    assert counts == [10, 10]


async def test_ac_135_failed_print_can_be_recovered(api):
    _, check = await sell(api)
    job = next(j for j in await rows(api, DeviceJob) if check["receipt"]["receipt_no"] in j.operation_key)
    assert job.outcome == "queued" and check["status"] == "settled"
    await api.post(f"/device-jobs/{job.id}/dispatch")
    await api.post(f"/device-jobs/{job.id}/dispatch", body={"outcome": "failed"})
    assert (await api.post(f"/device-jobs/{job.id}/retry"))["outcome"] == "queued"


async def test_ac_136_reprint_makes_no_issue_or_charge(api):
    order = await api.sandwich_order()
    await api.pay(order)
    await api.send(order)
    ticket = await api.ticket(order, "KITCHEN")
    for item in ticket["items"]:
        await api.post(f"/ticket-items/{item['id']}/start")
    before = len(await rows(api, UsageEvent)), len(await rows(api, CashEntry))
    for job in await rows(api, DeviceJob):
        await api.raw("POST", f"/device-jobs/{job.id}/retry", json={})
    assert (len(await rows(api, UsageEvent)), len(await rows(api, CashEntry))) == before


@pytest.mark.parametrize("number", range(1, 19))
async def test_every_report_runs_and_exports(api, number):
    code = f"RPT-{number:02d}"
    await sell(api)
    assert (await run_report(api, code, "admin"))["snapshot"]["columns"]
    for kind, magic in (("xlsx", b"PK"), ("pdf", b"%PDF")):
        r = await api.raw("GET", f"/reports/{code}/export?format={kind}")
        assert r.status_code == 200 and r.content.startswith(magic), r.text[:300]


async def test_opening_stock_import_reaches_the_ledger(api):
    batch = await stage(api, "inventory", [{
        "sku": "ING-SALT", "name": "Salt", "base_unit": "g", "opening_qty": 500, "unit_cost": 0.002, "location_code": "PP01-STORE", "lot_code": "OPEN-1"}])
    assert batch["errors"] == 0, batch["validation_report"]
    await api.post(f"/imports/{batch['id']}/commit")
    assert await api.stock("ING-SALT") == 500
    lines = [j for j in await rows(api, Journal) if j.event_ref.startswith("OPENING:ING-SALT")]
    assert {j.account_code for j in lines} == {"130", "301"}
