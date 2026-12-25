"""Acceptance criteria AC-035 to AC-072: orders, kitchen, bills, payments. One test per criterion."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.bil_pay_fin import CashEntry, Journal
from app.models.flr_ord_kds import Ticket
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import DeviceJob, Movement, UsageEvent
from app.services.housekeeping import run_checks

DAIRY = ("DAIRY_MILK",)


async def latte(api, order, *extra, qty=1, who="cashier", **body):
    return await api.add(order, "MNU-LATTE", "LRG", DAIRY + extra, qty=qty, who=who, **body)


async def paid_latte(api, *extra, qty=1):
    """A paid and sent takeaway latte, with its Bar ticket."""
    order = await api.open_order()
    await latte(api, order, *extra, qty=qty)
    await api.pay(order)
    await api.send(order)
    return order, await api.ticket(order, "BAR")


async def ten_dollar_order(api, **body):
    """The worked example of the SRS: 2 lattes, 1 extra shot, 1 sandwich, less the two-drink offer = USD 10."""
    order = await api.open_order(**body)
    await latte(api, order, "EXTRA_SHOT")
    await latte(api, order)
    await api.add(order, "MNU-SAND")
    check = await api.check(order)
    assert float(check["total"]) == 10.0
    return order, check


async def rows(api, model, *criteria):
    async with api.sessions() as db:
        return (await db.execute(select(model).where(*criteria).execution_options(all_outlets=True))).scalars().all()


# ── M05 orders ──────────────────────────────────────────────────────────────

async def test_ac_035_each_channel_has_its_own_required_fields(api):
    takeaway = await api.open_order()
    assert takeaway["pickup_no"] and not takeaway["session_id"]
    await api.refuse("POST", "/orders/open", 422, "TABLE_SESSION_REQUIRED", "cashier", {"channel": "dine_in"})
    await api.refuse("POST", "/orders/open", 422, "DELIVERY_DETAILS_REQUIRED", "cashier", {"channel": "delivery"})


async def test_ac_036_second_send_releases_only_the_new_item(api):
    _, order = await api.dine_in("T02")
    await latte(api, order, qty=2, who="server")
    first = await api.send(order, "server")
    await api.add(order, "MNU-CAKE", who="server")
    second = await api.send(order, "server")
    old = {t["id"] for t in first["tickets"]}
    new = [await api.get(f"/tickets/{t['id']}") for t in second["tickets"] if t["id"] not in old]
    assert sum(len(t["items"]) for t in new) == 1


async def test_ac_037_later_price_leaves_the_sent_line(api):
    _, order = await api.dine_in("T02")
    line = await latte(api, order, who="server")
    await api.send(order, "server")
    size = await api.variant("MNU-LATTE", "LRG")
    await api.patch(f"/variants/{size['id']}", "menu", {"price": 9})
    await api.check(order)
    kept = next(x for x in (await api.get(f"/orders/{order['id']}"))["lines"] if x["id"] == line["id"])
    assert float(kept["unit_price"]) == 3.0


async def test_ac_038_amending_sent_food_links_revisions(api):
    _, order = await api.dine_in("T02")
    line = await latte(api, order, who="server")
    await api.send(order, "server")
    changed = await api.post(f"/order-lines/{line['id']}/amend", "server", {"note": "Less ice"})
    assert changed["revision"] == 2 and changed["prior_snapshot"]
    await api.send(order, "server")
    tickets = [await api.get(f"/tickets/{t['id']}") for t in (await api.get(f"/orders/{order['id']}"))["tickets"]]
    revised = [t for t in tickets if any(i["line_revision"] == 2 for i in t["items"])]
    assert len(revised) == 1 and revised[0]["requires_note_ack"] is True


async def test_ac_039_option_and_note_are_separate_on_the_ticket(api):
    order = await api.open_order()
    await latte(api, order, "EXTRA_SHOT", note="No ice")
    await api.pay(order)
    await api.send(order)
    shown = (await api.ticket(order, "BAR"))["items"][0]["item_display"]
    assert shown["note"] == "No ice"
    assert "Shot" in str(shown["options"]) and "No ice" not in str(shown["options"])


async def test_ac_040_option_of_another_item_is_refused(api):
    order = await api.open_order()
    shot = await api.option("MNU-LATTE", "EXTRA_SHOT")
    sandwich = await api.variant("MNU-SAND")
    await api.refuse("POST", "/order-lines/add", 422, "FOREIGN_ITEM_OPTION", "cashier",
                     {"order_id": order["id"], "variant_id": sandwich["id"], "quantity": 1, "option_ids": [shot["id"]]})


async def _paid_mixed_order(api):
    order, check = await ten_dollar_order(api)
    await api.cash(check["id"], 10)
    await api.send(order)
    return order


async def test_ac_041_order_shows_ready_and_outstanding_items(api):
    order = await _paid_mixed_order(api)
    for item in (await api.ticket(order, "BAR"))["items"]:
        await api.post(f"/ticket-items/{item['id']}/start", "barista")
        await api.post(f"/ticket-items/{item['id']}/finish", "barista")
    progress = (await api.get(f"/orders/{order['id']}"))["fulfillment"]
    assert progress["ready"] > 0 and progress["outstanding"] > 0 and progress["state"] == "partially_ready", progress


async def _ready_latte(api):
    order, ticket = await paid_latte(api)
    await api.post(f"/ticket-items/{ticket['items'][0]['id']}/start", "barista")
    await api.post(f"/ticket-items/{ticket['items'][0]['id']}/finish", "barista")
    return order


async def test_ac_042_repeated_pickup_confirmation_is_one_handoff(api):
    order = await _ready_latte(api)
    handoff = await api.post("/handoffs", "cashier", {"order_id": order["id"], "recipient_ref": "Counter 1"})
    first = await api.post(f"/handoffs/{handoff['id']}/complete", "cashier")
    again = await api.post(f"/handoffs/{handoff['id']}/complete", "cashier")
    assert first["confirmed_at"][:26] == again["confirmed_at"][:26] and first["actor_id"] == api.logins["cashier"]["user"]["id"]
    done = [h for h in await api.get("/handoffs?page_size=200") if h["order_id"] == order["id"] and h["completed"]]
    assert len(done) == 1


async def test_ac_043_prepaid_order_waits_for_full_payment(api):
    order, check = await ten_dollar_order(api)
    await api.cash(check["id"], 4)
    r = await api.raw("POST", f"/orders/{order['id']}/submit", "cashier", json={})
    assert r.status_code == 409 and (await api.get(f"/orders/{order['id']}"))["tickets"] == []
    await api.qr(check["id"], 6, "KHQR-43")
    await api.provider_event("KHQR-43", "ev-43", 6)
    assert len((await api.send(order))["tickets"]) == 2


async def test_ac_044_flagged_note_stays_pending_until_acknowledged(api):
    order = await api.open_order()
    await latte(api, order, note="Nut allergy", dietary_flagged=True)
    await api.pay(order)
    await api.send(order)
    ticket = await api.ticket(order, "BAR")
    assert ticket["requires_note_ack"] is True and ticket["status"] == "queued"
    r = await api.raw("POST", f"/ticket-items/{ticket['items'][0]['id']}/start", "barista", json={})
    assert r.status_code == 409, r.text
    assert (await api.post(f"/tickets/{ticket['id']}/acknowledge", "barista"))["status"] == "acknowledged"


# ── M06 kitchen ─────────────────────────────────────────────────────────────

async def test_ac_045_drinks_and_food_reach_their_own_station(api):
    order = await _paid_mixed_order(api)
    bar, kitchen = await api.ticket(order, "BAR"), await api.ticket(order, "KITCHEN")
    assert bar["order_id"] == kitchen["order_id"] == order["id"]
    assert "Latte" in str(bar["items"]) and "Sandwich" in str(kitchen["items"])




async def test_ac_046_offline_display_queues_one_fallback_print(api):
    station = next(s for s in await api.get("/stations") if s["code"] == "BAR")
    await api.post(f"/stations/{station['id']}/activate", body={"display_online": False})
    order, ticket = await paid_latte(api)
    assert ticket["fallback_used"] is True
    await api.raw("POST", f"/orders/{order['id']}/submit", "cashier", json={})
    jobs = [j for j in await rows(api, DeviceJob) if ticket["id"] in f"{j.source_ref}{j.operation_key}{j.payload}" or ticket["doc_no"] in f"{j.source_ref}{j.operation_key}{j.payload}"]
    assert len(jobs) == 1


async def test_ac_047_repeated_send_leaves_one_ticket_per_station(api):
    order, _ = await paid_latte(api)
    for _ in range(3):
        await api.raw("POST", f"/orders/{order['id']}/submit", "cashier", json={"send_key": "same"})
    assert len((await api.get(f"/orders/{order['id']}"))["tickets"]) == 1


async def _timed_ticket(api, **minutes):
    _, ticket = await paid_latte(api)
    base = datetime(2026, 3, 10, 3, 0, tzinfo=timezone.utc)
    async with api.sessions() as db:
        row = (await db.execute(select(Ticket).where(Ticket.id == UUID(ticket["id"])))).scalar_one()
        for name, value in minutes.items():
            setattr(row, name, base + timedelta(minutes=value))
        row.status = "ready"
        await db.commit()
    return ticket["id"]


async def test_ac_048_elapsed_time_survives_a_refresh(api):
    ticket = await _timed_ticket(api, sent_at=0, started_at=0, ready_at=6)
    for _ in range(2):
        assert (await api.get(f"/tickets/{ticket}", "barista"))["active_prep_seconds"] == 360


async def test_ac_049_two_devices_start_one_latte_once(api):
    _, ticket = await paid_latte(api)
    before = await api.stock("ING-BEANS")
    for who in ("barista", "chef"):
        await api.raw("POST", f"/ticket-items/{ticket['items'][0]['id']}/start", who, json={})
    assert before - await api.stock("ING-BEANS") == 18


async def test_ac_050_cancel_before_start_costs_nothing_after_start_is_a_loss(api):
    _, untouched = await paid_latte(api)
    _, started = await paid_latte(api)
    before = await api.stock("ING-BEANS")
    await api.post(f"/ticket-items/{untouched['items'][0]['id']}/cancel", "barista", {"reason": "Guest left"})
    assert await api.stock("ING-BEANS") == before
    item = started["items"][0]["id"]
    await api.post(f"/ticket-items/{item}/start", "barista")
    await api.post(f"/ticket-items/{item}/cancel", "barista", {"reason": "Dropped"})
    assert before - await api.stock("ING-BEANS") == 18
    waste = [w for w in await api.get("/waste?page_size=200") if w["ticket_item_id"] == item]
    assert waste and all(w["already_issued"] for w in waste)


async def _remade_latte(api):
    order, ticket = await paid_latte(api)
    item = ticket["items"][0]["id"]
    await api.post(f"/ticket-items/{item}/start", "barista")
    remake = await api.post("/remakes", "barista", {"ticket_item_id": item, "reason": "Spilled"})
    done = await api.post(f"/remakes/{remake['id']}/authorize", "supervisor", {"start_immediately": True})
    return order, item, done


async def test_ac_051_remake_links_to_original_without_a_charge(api):
    order, item, remake = await _remade_latte(api)
    assert remake["ticket_item_id"] == item and remake["replacement_id"] and remake["reason"] == "Spilled"
    assert float((await api.get(f"/checks/{order['check']['id']}"))["total"]) == 3.0
    assert len((await api.get(f"/orders/{order['id']}"))["lines"]) == 1


async def test_ac_052_both_preparations_use_ingredients(api):
    before = await api.stock("ING-BEANS")
    await _remade_latte(api)
    assert before - await api.stock("ING-BEANS") == 36


async def test_ac_053_ticket_shows_acknowledgement_and_total_time(api):
    ticket = await _timed_ticket(api, sent_at=0, acknowledged_at=2, started_at=2, ready_at=8)
    shown = await api.get(f"/tickets/{ticket}", "supervisor")
    assert (shown["queue_age_seconds"], shown["total_elapsed_seconds"]) == (120, 480)


async def test_ac_054_reconnected_screen_keeps_the_original_send(api):
    station = next(s for s in await api.get("/stations") if s["code"] == "BAR")
    await api.post(f"/stations/{station['id']}/activate", body={"display_online": False})
    order, ticket = await paid_latte(api)
    job = next(j for j in await rows(api, DeviceJob) if ticket["doc_no"] in f"{j.source_ref}{j.operation_key}{j.payload}" or ticket["id"] in f"{j.source_ref}{j.operation_key}{j.payload}")
    await api.post(f"/device-jobs/{job.id}/dispatch")
    await api.post(f"/device-jobs/{job.id}/dispatch", body={"outcome": "acknowledged"})
    await api.post(f"/stations/{station['id']}/activate", body={"display_online": True})
    shown = await api.get("/tickets?page_size=200", "barista")
    mine = [t for t in shown if t["order_id"] == order["id"]]
    assert len(mine) == 1 and mine[0]["send_key"] == ticket["send_key"]


async def test_unacknowledged_ticket_alerts_the_supervisor(api):
    """FR-046/FR-053: housekeeping raises one alert for a ticket nobody picked up."""
    await paid_latte(api)
    async with api.sessions() as db:
        later = datetime.now(timezone.utc) + timedelta(minutes=30)
        assert await run_checks(db, later, with_stock=False) >= 1
        await db.commit()
        assert await run_checks(db, later, with_stock=False) == 0


# ── M07 bills ───────────────────────────────────────────────────────────────

async def test_ac_055_bill_is_recalculated_from_server_prices(api):
    order, _ = await ten_dollar_order(api)
    assert float((await api.check(order))["subtotal"]) == 11.0


async def test_ac_056_part_paid_bill_stays_open(api):
    _, check = await ten_dollar_order(api)
    await api.cash(check["id"], 4)
    now = await api.get(f"/checks/{check['id']}")
    assert now["status"] == "partially_paid" and float(now["balance_due"]) == 6.0
    assert (await api.raw("POST", f"/checks/{check['id']}/close", "cashier", json={})).status_code == 409


async def test_ac_057_split_quantity_cannot_be_allocated_twice(api):
    _, order = await api.dine_in("T02")
    line = await latte(api, order, qty=2, who="server")
    await api.check(order)
    check = order["check"]["id"]
    share = [{"line_id": line["id"], "quantity": 1}]
    r = await api.raw("POST", f"/checks/{check}/split", "cashier", json={"split_method": "by_item", "groups": [share, share, share]})
    assert r.status_code == 409 and r.json()["code"] == "OVER_ALLOCATED_QUANTITY"
    split = await api.post(f"/checks/{check}/split", "cashier", {"split_method": "by_item", "groups": [share, share]})
    assert len(split["children"]) == 2


async def test_ac_058_discount_shares_add_up_to_the_cent(api):
    order = await api.open_order()
    for _ in range(3):
        await latte(api, order)
    check = await api.check(order)
    lines = (await api.get(f"/checks/{check['id']}"))["check_lines"]
    shares = [round(float(x["allocated_discount"]), 2) for x in lines]
    assert len(shares) == 3 and round(sum(shares), 2) == float(check["discount"]) == 1.0
    assert max(shares) - min(shares) <= 0.011


async def _three_ways(api):
    _, order = await api.dine_in("T02")
    await latte(api, order, "EXTRA_SHOT", who="server")
    await latte(api, order, who="server")
    await api.add(order, "MNU-SAND", who="server")
    check = await api.check(order)
    split = await api.post(f"/checks/{check['id']}/split", "cashier", {"split_method": "equal", "parts": 3})
    return order, check, split["children"]


async def test_ac_059_ten_dollars_three_ways(api):
    _, _, children = await _three_ways(api)
    assert sorted(float(c["total"]) for c in children) == [3.33, 3.33, 3.34]


async def test_ac_060_paid_share_is_protected(api):
    _, check, children = await _three_ways(api)
    await api.cash(children[0]["id"], float(children[0]["total"]))
    split = next(s for s in await api.get("/splits?page_size=200") if s["source_id"] == check["id"])
    await api.refuse("POST", f"/splits/{split['id']}/reverse", 409, "PAID_PORTION_PROTECTED", "cashier", {"reason": "Change of plan"})


async def test_ac_061_preview_uses_no_receipt_number(api):
    order = await api.sandwich_order()
    check = await api.check(order)
    preview = await api.post("/receipts", "cashier", {"check_id": check["id"], "preview": True})
    assert not preview.get("is_final")
    first = (await api.pay(order))["receipt"]["receipt_no"]
    second = (await api.pay(await api.sandwich_order()))["receipt"]["receipt_no"]
    assert int(second[-5:]) == int(first[-5:]) + 1


async def test_ac_062_reprint_keeps_number_and_drawer(api):
    receipt = (await api.pay(await api.sandwich_order()))["receipt"]
    before = len(await rows(api, CashEntry))
    for n in (1, 2):
        again = await api.post(f"/receipts/{receipt['id']}/reprint", "cashier")
        assert again["receipt_no"] == receipt["receipt_no"] and again["reprint_count"] == n
    assert len(await rows(api, CashEntry)) == before
    pdf = await api.raw("GET", f"/receipts/{receipt['id']}/pdf", "cashier")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


async def test_ac_063_complimentary_latte_still_uses_coffee(api):
    order = await api.open_order()
    line = await latte(api, order)
    comp = await api.post("/overrides", "cashier", {"line_id": line["id"], "override_type": "comp", "reason": "Long wait"})
    await api.post(f"/overrides/{comp['id']}/approve", "supervisor")
    check = await api.check(order)
    assert float(check["total"]) == 0
    await api.post(f"/checks/{check['id']}/close", "cashier")
    before = await api.stock("ING-BEANS")
    await api.send(order)
    await api.post(f"/ticket-items/{(await api.ticket(order, 'BAR'))['items'][0]['id']}/start", "barista")
    assert before - await api.stock("ING-BEANS") == 18


async def test_ac_064_paid_shares_report_once_and_free_the_table(api):
    order, check, children = await _three_ways(api)
    await api.send(order, "server")
    for station, who in (("BAR", "barista"), ("KITCHEN", "chef")):
        for item in (await api.ticket(order, station))["items"]:
            await api.post(f"/ticket-items/{item['id']}/start")
            await api.post(f"/ticket-items/{item['id']}/finish")
    handoff = await api.post("/handoffs", "server", {"order_id": order["id"], "handoff_type": "table"})
    await api.post(f"/handoffs/{handoff['id']}/complete", "server")
    for child in children:
        await api.cash(child["id"], float(child["total"]))
    assert (await api.get(f"/checks/{check['id']}"))["status"] == "closed"
    ids = {c["doc_no"] for c in children} | {check["doc_no"]}
    sales = [j for j in await rows(api, Journal, Journal.account_code == "400") if any(i in j.event_ref for i in ids)]
    assert round(sum(float(j.credit) - float(j.debit) for j in sales), 2) == 10.0
    assert (await api.table("T02"))["active_session"] is None


# ── M08 payments ────────────────────────────────────────────────────────────

async def test_ac_065_cash_and_qr_settle_one_bill(api):
    _, check = await ten_dollar_order(api)
    await api.cash(check["id"], 4)
    await api.qr(check["id"], 6, "KHQR-65")
    assert (await api.provider_event("KHQR-65", "ev-65", 6)).json()["data"]["outcome"] == "applied"
    now = await api.get(f"/checks/{check['id']}")
    assert now["status"] == "settled" and float(now["balance_due"]) == 0


async def test_ac_066_change_is_received_less_applied(api):
    _, check = await ten_dollar_order(api)
    tender = await api.cash(check["id"], 12)
    assert (float(tender["received"]), float(tender["applied"]), float(tender["change_amount"])) == (12.0, 10.0, 2.0)


async def test_ac_067_only_a_matching_signed_event_pays(api):
    _, check = await ten_dollar_order(api)
    await api.cash(check["id"], 4)
    tender = await api.qr(check["id"], 6, "KHQR-67")
    assert (await api.provider_event("KHQR-67", "bad-1", 6, signature="forged")).status_code == 401
    assert (await api.provider_event("KHQR-67", "bad-2", 6, merchant="SOMEONE")).status_code == 403
    await api.provider_event("KHQR-67", "bad-3", 5)
    assert (await api.get(f"/tenders/{tender['id']}"))["status"] != "applied"
    assert float((await api.get(f"/checks/{check['id']}"))["balance_due"]) == 6.0


async def test_ac_068_identical_callbacks_apply_once(api):
    _, check = await ten_dollar_order(api)
    await api.qr(check["id"], 10, "KHQR-68")
    ids = {(await api.provider_event("KHQR-68", "ev-68", 10)).json()["data"]["id"] for _ in range(3)}
    now = await api.get(f"/checks/{check['id']}")
    assert len(ids) == 1 and float(now["paid_total"]) == 10.0


async def _refund(api, tender_id, amount):
    refund = await api.post("/refunds", "cashier", {"tender_id": tender_id, "amount": amount, "reason": "Wrong drink"})
    await api.post(f"/refunds/{refund['id']}/approve", "supervisor")
    return await api.post(f"/refunds/{refund['id']}/submit", "cashier")


async def test_ac_069_refunds_cannot_exceed_what_is_left(api):
    _, check = await ten_dollar_order(api)
    tender = await api.cash(check["id"], 6)
    assert (await _refund(api, tender["id"], 2))["status"] == "confirmed"
    r = await api.raw("POST", "/refunds", "cashier", json={"tender_id": tender["id"], "amount": 4.01, "reason": "Too much"})
    assert r.status_code in (409, 422), r.text
    assert (await _refund(api, tender["id"], 4))["status"] == "confirmed"


async def test_ac_070_refund_returns_no_ingredients(api):
    order, ticket = await paid_latte(api)
    await api.post(f"/ticket-items/{ticket['items'][0]['id']}/start", "barista")
    before = len(await rows(api, Movement))
    tender = next(t for t in await api.get("/tenders?page_size=200") if t["check_id"] == order["check"]["id"])
    await _refund(api, tender["id"], 3)
    assert len(await rows(api, Movement)) == before


async def _riel_drawer(api):
    terminal = next(t for t in await api.get("/terminals") if t["enabled"])
    await api.post("/shifts/start", "cashier", {"terminal_id": terminal["id"], "currency": "KHR", "float_amount": 0})


async def test_ac_071_riel_payment_keeps_its_rate(api):
    await _riel_drawer(api)
    _, check = await ten_dollar_order(api)
    tender = await api.cash(check["id"], 40000, "KHR")
    assert (float(tender["applied"]), float(tender["fx_rate_snapshot"])) == (10.0, 4000.0)


async def test_ac_072_new_rate_leaves_old_receipt(api):
    await _riel_drawer(api)
    _, check = await ten_dollar_order(api)
    await api.cash(check["id"], 40000, "KHR")
    receipt = (await api.get(f"/checks/{check['id']}"))["receipt"]
    rate = await api.post("/fx-rates", "finance", {"from_currency": "USD", "to_currency": "KHR", "rate": 4100})
    await api.post(f"/fx-rates/{rate['id']}/publish", "finance")
    kept = (await api.get(f"/receipts/{receipt['id']}"))["snapshot"]["tenders"][0]
    assert (float(kept["received"]), float(kept["fx_rate"])) == (40000.0, 4000.0)


async def test_unconfirmed_qr_payment_becomes_uncertain(api):
    """NFR-13: a QR payment without an answer is flagged, and a supervisor can verify it by reference."""
    _, check = await ten_dollar_order(api)
    tender = await api.qr(check["id"], 10, "KHQR-LATE")
    async with api.sessions() as db:
        await run_checks(db, datetime.now(timezone.utc) + timedelta(minutes=30), with_stock=False)
        await db.commit()
    assert (await api.get(f"/tenders/{tender['id']}"))["status"] == "uncertain"
    assert (await api.post(f"/tenders/{tender['id']}/authorize", "supervisor", {"provider_ref": "BANK-778"}))["status"] in {"verified", "applied"}


@pytest.mark.parametrize("enabled", [True, False])
async def test_simulated_confirmation_only_works_in_test_mode(api, monkeypatch, enabled):
    monkeypatch.setattr(settings, "PAYMENT_TEST_MODE", enabled)
    _, check = await ten_dollar_order(api)
    tender = await api.post("/tenders", "cashier", {"check_id": check["id"], "method": "qr", "currency": "USD", "received": 10})
    r = await api.raw("POST", "/payment-events/simulate", "cashier", json={"tender_id": tender["id"]})
    assert r.status_code == (200 if enabled else 403), r.text
    assert (await api.get(f"/checks/{check['id']}"))["status"] == ("settled" if enabled else "open")


async def test_usage_rows_match_movements(api):
    _, ticket = await paid_latte(api)
    await api.post(f"/ticket-items/{ticket['items'][0]['id']}/start", "barista")
    usage = [u for u in await rows(api, UsageEvent) if str(u.ticket_item_id) == ticket["items"][0]["id"]]
    assert usage and all(u.movement_id for u in usage)
