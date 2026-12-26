"""Quick sign-in with a PIN on a shared tablet."""
from sqlalchemy import select

from app.models.iam_mnu_prc import LoginHistory, UserPin
from tests.helpers import SEED_PASSWORD, choose_own_password

PIN = "2580"


async def _set(api, who="cashier", pin=PIN, device=None):
    return (await api.post("/auth/pin", who, {"password": SEED_PASSWORD, "pin": pin, "device_token": device}))["device_token"]


async def _people(api, device):
    r = await api.client.post("/api/v1/auth/pin/people", json={"device_token": device})
    assert r.status_code == 200
    return r.json()["data"]


async def _pin(api, device, user_id, pin=PIN, **extra):
    return await api.client.post("/api/v1/auth/pin/login", json={"device_token": device, "user_id": user_id, "pin": pin, **extra})


async def _user_id(api, who):
    return (await api.get("/auth/me", who))["user"]["id"]


async def test_pin_works_only_on_a_device_where_the_password_was_used(api):
    device = await _set(api)
    cashier = await _user_id(api, "cashier")
    assert [(p["id"], p["blocked"]) for p in await _people(api, device)] == [(cashier, False)]
    assert (await _pin(api, device, cashier)).json()["data"]["roles"] == ["CASH"]
    # An unknown device sees no names and cannot use a right PIN
    for other in ("", "made-up-device", None):
        assert await _people(api, other) == []
        assert (await _pin(api, other, cashier)).status_code == 401
    # Another person is not on this tablet until they use their own password on it
    await _set(api, "server", "1357")
    server = await _user_id(api, "server")
    assert (await _pin(api, device, server, "1357")).status_code == 401
    data = await api.login("server", trust_device=True, device_token=device)
    assert data["device_token"] == device
    assert (await _pin(api, device, server, "1357")).status_code == 200
    # A made-up device name is never accepted; a new one is given
    assert (await api.login("server", trust_device=True, device_token="made-up-device"))["device_token"] not in ("made-up-device", device)
    # Without a PIN the device is not remembered
    assert "device_token" not in await api.login("barista", trust_device=True)


async def test_wrong_pins_block_the_pin_but_not_the_password(api):
    device = await _set(api)
    cashier = await _user_id(api, "cashier")
    for left in (4, 3, 2, 1):
        r = await _pin(api, device, cashier, "9999")
        assert r.status_code == 400 and r.json()["code"] == "INVALID_PIN", r.text
        assert (r.json().get("details") or r.json()["error"]["details"])["tries_left"] == left
    assert (await _pin(api, device, cashier, "9999")).status_code == 423
    r = await _pin(api, device, cashier)
    assert r.status_code == 423 and r.json()["code"] == "PIN_BLOCKED"
    await api.refuse("POST", "/auth/unlock", 423, "PIN_BLOCKED", "cashier", {"pin": PIN})
    assert (await _people(api, device))[0]["blocked"] is True
    await api.login("cashier")
    assert (await _pin(api, device, cashier)).status_code == 200
    async with api.sessions() as db:
        rows = (await db.execute(select(LoginHistory.outcome, LoginHistory.detail).where(LoginHistory.login_name == "cashier"))).all()
        assert ("success", "PIN") in rows and ("pin_failed", "INVALID_PIN") in rows
        assert PIN not in (await db.execute(select(UserPin.pin_hash))).scalar_one()


async def test_switching_person_signs_the_previous_one_out(api):
    device = await _set(api)
    await _set(api, "server", "1357", device)
    old = api.logins["cashier"]
    r = await _pin(api, device, await _user_id(api, "server"), "1357", previous_refresh_token=old["refresh_token"], outlet_id=api.outlet)
    assert r.json()["data"]["user"]["login_name"] == "server"
    await api.refuse("GET", "/auth/me", 401, "SESSION_REVOKED", "cashier")
    assert (await api.client.post("/api/v1/auth/refresh", json={"refresh_token": old["refresh_token"]})).status_code == 401


async def test_pin_unlocks_the_idle_screen(api):
    await _set(api)
    await api.refuse("POST", "/auth/unlock", 400, "INVALID_PIN", "cashier", {"pin": "9999"})
    assert (await api.post("/auth/unlock", "cashier", {"pin": PIN}))["unlocked"]
    assert (await api.post("/auth/unlock", "cashier", {"password": SEED_PASSWORD}))["unlocked"]
    await api.refuse("POST", "/auth/unlock", 403, "PIN_NOT_ALLOWED", "server", {"pin": PIN})


async def test_setting_a_pin_needs_the_password_and_a_good_pin(api):
    await api.refuse("POST", "/auth/pin", 400, "INVALID_PASSWORD", "cashier", {"password": "wrong", "pin": PIN})
    for pin, code in (("123", "PIN_FORMAT"), ("12345", "PIN_FORMAT"), ("12a4", "PIN_FORMAT"), ("1111", "WEAK_PIN"), ("1234", "WEAK_PIN"), ("9876", "WEAK_PIN"), ("1212", "WEAK_PIN")):
        await api.refuse("POST", "/auth/pin", 422, code, "cashier", {"password": SEED_PASSWORD, "pin": pin})
    assert (await api.get("/auth/me", "cashier"))["pin"] == {"set": False, "allowed": True}


async def test_roles_with_a_second_factor_have_no_pin(api):
    for who in ("admin", "finance"):
        assert (await api.get("/auth/me", who))["pin"]["allowed"] is False
        await api.refuse("POST", "/auth/pin", 403, "PIN_NOT_ALLOWED", who, {"password": SEED_PASSWORD, "pin": PIN})
    # A person who becomes an administrator later loses the PIN at once
    device = await _set(api)
    cashier = await _user_id(api, "cashier")
    await api.post("/grants", "admin", {"user_id": cashier, "outlet_id": api.outlet, "role_code": "ADM"})
    assert await _people(api, device) == []
    assert (await _pin(api, device, cashier)).status_code == 401


async def test_new_password_suspension_and_removal_end_the_pin_on_devices(api):
    device = await _set(api)
    cashier = await _user_id(api, "cashier")
    await api.patch(f"/users/{cashier}", "admin", {"password": "Temporary#2026"})
    assert await _people(api, device) == []
    await choose_own_password(api, "cashier", "Temporary#2026", "Another#2026")
    await api.login("cashier", "Another#2026", trust_device=True)
    device = await _set_with(api, "Another#2026")
    assert len(await _people(api, device)) == 1
    await api.post("/auth/pin/forget-device", "cashier", {"device_token": device})
    assert await _people(api, device) == []
    device = await _set_with(api, "Another#2026")
    await api.call("DELETE", "/auth/pin", "cashier")
    assert await _people(api, device) == [] and (await api.get("/auth/me", "cashier"))["pin"]["set"] is False
    device = await _set_with(api, "Another#2026")
    await api.post(f"/users/{cashier}/disable", "admin", {"reason": "left"})
    assert (await _pin(api, device, cashier)).status_code == 401


async def _set_with(api, password):
    return (await api.post("/auth/pin", "cashier", {"password": password, "pin": PIN}))["device_token"]
