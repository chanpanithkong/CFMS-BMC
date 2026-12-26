"""SEC-08 / SEC-27: the published demo password opens nothing, and a password somebody else gave must be replaced."""
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, settings
from app.core.security import DEMO_PASSWORD
from app.models.iam_mnu_prc import AuthSession, User
from app.set_password import set_password
from tests.helpers import choose_own_password

pytestmark = pytest.mark.asyncio
OWN = "Coffee&Rain42"


async def sign_in(api, name, password):
    r = await api.client.post("/api/v1/auth/login", json={"login_name": name, "password": password})
    return r.status_code, r.json().get("code"), r.json().get("data")


async def first_password(api, token, password):
    r = await api.client.post("/api/v1/auth/first-password", json={"change_token": token, "new_password": password})
    return r.status_code, r.json().get("code")


async def test_demo_password_opens_nothing_in_a_real_system(api, monkeypatch):
    await api.login("admin")
    monkeypatch.setattr(settings, "ALLOW_DEMO_LOGINS", False)
    for name in ("admin", "cashier"):
        assert (await sign_in(api, name, DEMO_PASSWORD))[:2] == (403, "DEMO_PASSWORD_BLOCKED")
    # A wrong password still gets the ordinary answer
    assert (await sign_in(api, "admin", "wrong-1234"))[:2] == (401, "INVALID_CREDENTIALS")
    body = {"login_name": "newbie", "full_name": "New", "password": DEMO_PASSWORD}
    await api.refuse("POST", "/users", 422, "DEMO_PASSWORD", "admin", body)
    await api.refuse("POST", "/auth/password", 422, "DEMO_PASSWORD", "admin", {"current_password": DEMO_PASSWORD, "new_password": DEMO_PASSWORD})


async def test_first_administrator_password_from_the_server(api, monkeypatch):
    await api.login("admin")
    monkeypatch.setattr(settings, "ALLOW_DEMO_LOGINS", False)
    async with api.sessions() as db:
        await set_password(db, "admin", OWN)
    # Sessions that were open are over
    assert (await api.raw("GET", "/auth/me", "admin")).status_code == 401
    status, _, data = await sign_in(api, "admin", OWN)
    assert status == 200 and data["access_token"]


async def test_reset_gives_a_temporary_password_and_the_person_chooses_their_own(api):
    await api.login("cashier")
    users = {u["login_name"]: u["id"] for u in await api.get("/users?page_size=50")}
    reset = await api.post(f"/users/{users['cashier']}/reset-password")
    temporary = reset["temporary_password"]
    assert (await api.raw("GET", "/auth/me", "cashier")).status_code == 401
    status, _, data = await sign_in(api, "cashier", temporary)
    assert status == 200 and data["password_change_required"] and "access_token" not in data and "refresh_token" not in data
    token = data["change_token"]
    # The step gives no access by itself
    r = await api.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert await first_password(api, token, "short1") == (422, "WEAK_PASSWORD")
    assert await first_password(api, token, temporary) == (422, "SAME_PASSWORD")
    bundle = await choose_own_password(api, "cashier", temporary, OWN)
    assert bundle["access_token"] and bundle["user"]["must_change_password"] is False
    # Once used, neither the step nor the temporary password works again
    assert await first_password(api, token, "Another#2026") == (401, "INVALID_CHALLENGE")
    assert (await sign_in(api, "cashier", temporary))[0] == 401
    assert (await sign_in(api, "cashier", OWN))[2]["access_token"]


async def test_reset_needs_the_right_and_never_the_own_account(api):
    users = {u["login_name"]: u["id"] for u in await api.get("/users?page_size=50")}
    await api.refuse("POST", f"/users/{users['server']}/reset-password", 403, "PERMISSION_DENIED", "cashier")
    await api.refuse("POST", f"/users/{users['admin']}/reset-password", 409, "OWN_ACCOUNT", "admin")
    text = str(await api.post(f"/users/{users['server']}/reset-password"))
    async with api.sessions() as db:
        user = (await db.execute(select(User).where(User.login_name == "server"))).scalar_one()
        assert user.must_change_password and user.password_hash not in text
        assert not (await db.execute(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)))).first()


@pytest.mark.parametrize("key", ["", "short", "cfms-bmc-enterprise-jwt-secret-key-2026-prod-ready", "replace-with-64-char-random-secret-in-production"])
async def test_server_refuses_a_published_or_weak_key(key):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, JWT_SECRET_KEY=key, ALLOW_DEMO_LOGINS=False)
    assert Settings(_env_file=None, JWT_SECRET_KEY="k" * 40, ALLOW_DEMO_LOGINS=False).JWT_SECRET_KEY == "k" * 40
