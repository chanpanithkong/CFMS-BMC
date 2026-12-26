"""The map of the room on the Tables screen."""
from sqlalchemy import select

from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent

PLACE = {"x": 300, "y": 40, "w": 240, "h": 130, "shape": "rect"}


async def _tables(api):
    return {t["label"]: t for t in (await api.get("/front-office/board", "server"))["tables"]}


async def test_arranged_tables_keep_their_place(api):
    before = await _tables(api)
    t1, t2, terrace = before["T01"], before["T02"], before["T05"]
    # The sample tables have an old position without a size, so nobody arranged them yet
    assert t1["place"] is None
    path = f"/areas/{t1['area']['id']}/map"
    await api.call("PUT", path, "server", json={"places": {t1["id"]: PLACE, t2["id"]: {**PLACE, "x": 0, "w": 130, "shape": "round"}}})
    after = await _tables(api)
    assert after["T01"]["place"] == PLACE and after["T02"]["place"]["shape"] == "round" and after["T03"]["place"] is None

    # One wrong table and nothing is saved
    moved = {**PLACE, "x": 500}
    body = {"places": {t1["id"]: moved, terrace["id"]: PLACE}}
    await api.refuse("PUT", path, 409, "TABLE_NOT_IN_AREA", "server", body)
    for wrong in ({**PLACE, "x": 800}, {**PLACE, "y": -10}, {**PLACE, "w": 10}, {**PLACE, "shape": "star"}, {**PLACE, "y": 1990}, {"x": 1, "y": 1}, None):
        await api.refuse("PUT", path, 422, "INVALID_PLACE", "server", {"places": {t1["id"]: wrong}})
    await api.refuse("PUT", path, 422, "INVALID_PLACE", "server", {"places": {}})
    assert (await _tables(api))["T01"]["place"] == PLACE


async def test_only_who_may_change_tables_can_arrange(api):
    t1 = (await _tables(api))["T01"]
    path, body = f"/areas/{t1['area']['id']}/map", {"places": {t1["id"]: PLACE}}
    await api.refuse("PUT", path, 403, "PERMISSION_DENIED", "cashier", body)
    await api.call("PUT", path, "server", json=body)
    async with api.sessions() as db:
        found = (await db.execute(select(AuditEvent.before_after).where(AuditEvent.source_ref == t1["id"]))).scalars().all()
    assert any(e["after"].get("map_position") == PLACE for e in found)
