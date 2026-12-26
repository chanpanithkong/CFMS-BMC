"""The screen that faces the guest."""
from datetime import timedelta
from io import BytesIO

from PIL import Image
from sqlalchemy import select

from app.core.config import settings
from app.models.iam_mnu_prc import CustomerScreen
from tests.test_menu_photos import _picture

BASE = "/front-office/customer-screens"


async def _connect(api, who="cashier"):
    made = await api.post(BASE, who)
    res = await api.client.post("/api/v1/customer-screen/connect", json={"code": made["code"]})
    assert res.status_code == 200, res.text
    return made, res.json()["data"]["token"]


async def _look(api, token):
    return await api.client.get("/api/v1/customer-screen", headers={"X-Screen-Token": token})


async def _shown(api, token):
    res = await _look(api, token)
    assert res.status_code == 200, res.text
    return res.json()["data"]


async def _show(api, made, order=None, **body):
    return await api.call("PUT", f"{BASE}/{made['id']}", "cashier", json={"order_id": order and order["id"], **body})


async def test_guest_sees_the_order_until_it_is_paid(api):
    made, token = await _connect(api)
    assert (await _shown(api, token))["order"] is None
    order = await api.open_order(guest_note="Dara 012 345 678")
    await api.add(order, "MNU-SAND", qty=2)
    await _show(api, made, order)
    first = await _look(api, token)
    assert "Dara" not in first.text and "012" not in first.text
    seen = first.json()["data"]["order"]
    bill = await api.check(order)
    seen = (await _shown(api, token))["order"]
    assert seen["lines"][0]["quantity"] == 2 and seen["balance"] == float(bill["balance_due"]) > 0 and not seen["paid"]
    assert "STD" not in str(seen["lines"][0]["size_code"])

    await _show(api, made, order, check_id=bill["id"], method="qr")
    assert (await _shown(api, token))["order"]["method"] == "qr"
    await api.cash(bill["id"], 20)
    seen = (await _shown(api, token))["order"]
    assert seen["paid"] and seen["balance"] == 0 and seen["change"] == {"amount": round(20 - float(bill["balance_due"]), 2), "currency": "USD"}
    await _show(api, made)
    assert (await _shown(api, token))["order"] is None


async def test_a_share_of_a_split_bill_has_its_own_amount(api):
    made, token = await _connect(api)
    order = await api.sandwich_order()
    bill = await api.check(order)
    await api.post(f"/checks/{bill['id']}/split", "cashier", {"split_method": "equal", "parts": 2})
    await _show(api, made, order)
    whole = (await _shown(api, token))["order"]
    assert not whole["is_share"] and whole["balance"] == float(bill["total"])
    share = (await api.get(f"/checks/{bill['id']}"))["children"][0]
    await _show(api, made, order, check_id=share["id"], method="cash")
    seen = (await _shown(api, token))["order"]
    assert seen["is_share"] and seen["balance"] == float(share["balance_due"]) < whole["balance"]
    await api.cash(share["id"], share["balance_due"])
    seen = (await _shown(api, token))["order"]
    assert seen["paid"] and seen["change"] is None


async def test_order_goes_away_when_the_till_is_silent(api):
    made, token = await _connect(api)
    order = await api.sandwich_order()
    await _show(api, made, order)
    assert (await _shown(api, token))["order"]
    async with api.sessions() as db:
        (await db.execute(select(CustomerScreen))).scalar_one().shown_at -= timedelta(minutes=2)
        await db.commit()
    assert (await _shown(api, token))["order"] is None


async def test_connecting_is_safe(api):
    made, token = await _connect(api)
    again = await api.client.post("/api/v1/customer-screen/connect", json={"code": made["code"]})
    assert again.status_code == 404
    for wrong in ("", "00000000", None):
        assert (await api.client.post("/api/v1/customer-screen/connect", json={"code": wrong})).status_code == 404
        assert (await _look(api, wrong or "")).status_code == 401
    # The token opens nothing else
    board = await api.client.get("/api/v1/front-office/board", headers={"Authorization": f"Bearer {token}", "X-Screen-Token": token})
    assert board.status_code == 401
    await api.refuse("POST", BASE, 403, "PERMISSION_DENIED", "barista")
    assert (await api.get(f"{BASE}/{made['id']}", "cashier")) == {"connected": True, "answering": True, "code_valid": False}

    old = await api.post(BASE, "cashier")
    async with api.sessions() as db:
        row = (await db.execute(select(CustomerScreen).where(CustomerScreen.token_hash.is_(None)))).scalar_one()
        row.code_until -= timedelta(minutes=11)
        await db.commit()
    assert (await api.client.post("/api/v1/customer-screen/connect", json={"code": old["code"]})).status_code == 404
    await api.call("DELETE", f"{BASE}/{made['id']}", "cashier")
    assert (await _look(api, token)).status_code == 401
    await api.refuse("PUT", f"{BASE}/{made['id']}", 404, "SCREEN_NOT_FOUND", "cashier")


async def test_khqr_picture_is_whole_and_only_for_administrators(api, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "files"))
    monkeypatch.setattr(settings, "MINIO_ENDPOINT", "127.0.0.1:1")
    _, token = await _connect(api)
    files = {"files": {"file": ("khqr.png", _picture((800, 1200), "PNG"))}}
    for who in ("cashier", "supervisor", "menu"):
        await api.call("POST", "/front-office/khqr-picture", who, status=403, code="PERMISSION_DENIED", **files)
    name = (await api.call("POST", "/front-office/khqr-picture", "admin", **files))["khqr_picture"]
    assert (await _shown(api, token))["khqr_picture"] == name
    assert Image.open(BytesIO((await api.client.get(f"/api/v1/menu-photos/{name}")).content)).size == (800, 1200)
    await api.call("DELETE", "/front-office/khqr-picture", "admin")
    assert (await _shown(api, token))["khqr_picture"] is None
