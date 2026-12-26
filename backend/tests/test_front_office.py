"""The live board behind the front office app (tablets and phones)."""
from sqlalchemy import event


async def _board(api, who="cashier", **kw):
    return await api.get("/front-office/board", who, **kw)


async def _order(api, order, who="cashier"):
    return next((o for o in (await _board(api, who))["orders"] if o["id"] == order["id"]), None)


async def test_board_follows_a_table_from_seating_to_payment(api):
    session, order = await api.dine_in("T02", 3)
    table = next(t for t in (await _board(api, "server"))["tables"] if t["label"] == "T02")
    assert table["session"]["id"] == session["id"] and table["session"]["guests"] == 3
    # An order without items is not work for anybody yet
    assert await _order(api, order, "server") is None

    await api.add(order, "MNU-SAND", who="server", note="no mayo")
    row = await _order(api, order, "server")
    assert row["table_label"] == "T02" and row["service_policy"] == "postpay"
    assert [(line["state"], line["note"]) for line in row["lines"]] == [("unsent", "no mayo")]
    assert row["check"]["balance"] == row["check"]["total"] > 0
    await api.post("/seat-allocations", "server", {"session_id": session["id"], "line_id": row["lines"][0]["id"], "seat_no": 2, "quantity": 1})
    assert [(s["seat_no"], s["quantity"]) for s in (await _order(api, order, "server"))["lines"][0]["seats"]] == [(2, 1.0)]

    await api.send(order, "server")
    assert (await _order(api, order, "server"))["lines"][0]["state"] == "queued"
    ticket = await api.ticket(order, "KITCHEN")
    active = await api.get("/tickets?status=queued,preparing", "barista")
    assert ticket["id"] in [t["id"] for t in active] and {t["status"] for t in active} <= {"queued", "preparing"}
    await api.post(f"/tickets/{ticket['id']}/acknowledge", "barista", {"confirm_notes": True})
    await api.post("/tickets/start", "barista", {"ticket_id": ticket["id"]})
    assert (await _order(api, order, "server"))["lines"][0]["state"] == "preparing"
    for item in ticket["items"]:
        await api.post(f"/ticket-items/{item['id']}/finish", "barista")
    assert (await _order(api, order, "server"))["lines"][0]["state"] == "ready"
    handoff = await api.post("/handoffs", "server", {"order_id": order["id"], "handoff_type": "table_service"})
    await api.post(f"/handoffs/{handoff['id']}/complete", "server")

    row = await _order(api, order, "server")
    assert row["status"] == "fulfilled" and row["lines"][0]["state"] == "served"
    await api.pay(order)
    assert await _order(api, order, "server") is None


async def test_board_adds_up_the_shares_of_a_split_bill(api):
    order = await api.sandwich_order(qty=2)
    check = await api.check(order)
    split = await api.post(f"/checks/{check['id']}/split", "cashier", {"split_method": "equal", "parts": 2})
    row = (await _order(api, order))["check"]
    assert row["status"] == "split" and row["balance"] == check["total"]
    detail = await api.get(f"/checks/{check['id']}", "cashier")
    await api.cash(detail["children"][0]["id"], detail["children"][0]["balance_due"])
    row = (await _order(api, order))["check"]
    assert split and 0 < row["balance"] < check["total"] and row["paid"] + row["balance"] == check["total"]


async def test_board_shows_each_role_only_its_own_part(api):
    order = await api.sandwich_order()
    cashier = await _board(api)
    assert cashier["khr_rate"] and cashier["outlet"]["code"] == "PP01"
    assert "amount" in (await _order(api, order))["lines"][0]

    barista = await _board(api, "barista")
    seen = next(o for o in barista["orders"] if o["id"] == order["id"])
    assert seen["check"] is None and "amount" not in seen["lines"][0]
    assert barista["tables"] == [] and barista["shifts"] == []
    assert (await _board(api, "server"))["shifts"] == []

    await api.call("GET", "/front-office/board", "stock", status=403)
    assert (await api.client.get("/api/v1/front-office/board")).status_code == 401


async def test_board_stays_inside_the_outlet(api):
    order = await api.sandwich_order()
    other = await api.get("/front-office/board", "admin", outlet=await api.outlet_id("SR01"), status=(200, 403))
    assert order["id"] not in str(other)


async def test_board_asks_the_database_the_same_number_of_questions_for_more_orders(api):
    engine = api.sessions.kw["bind"].sync_engine
    count = 0

    def seen(*_):
        nonlocal count
        count += 1

    await api.sandwich_order()
    event.listen(engine, "before_cursor_execute", seen)
    await _board(api)
    first, count = count, 0
    event.remove(engine, "before_cursor_execute", seen)
    for _ in range(4):
        await api.sandwich_order()
    event.listen(engine, "before_cursor_execute", seen)
    await _board(api)
    event.remove(engine, "before_cursor_execute", seen)
    assert count == first
