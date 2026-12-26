"""QUICK_LOGIN is for testing: off by default, and only for a person at the computer that runs the system."""
import pytest

from app.core.config import Settings, settings

pytestmark = pytest.mark.asyncio
HERE = {"X-From-This-Computer": "1", "Host": "localhost:8081"}


async def names(api, headers):
    return (await api.client.get("/api/v1/auth/quick-login", headers=headers)).json()["data"]


async def enter(api, name, headers):
    return await api.client.post("/api/v1/auth/quick-login", headers=headers, json={"login_name": name})


async def test_off_by_default(api):
    assert Settings(_env_file=None, ALLOW_DEMO_LOGINS=True).QUICK_LOGIN is False
    assert await names(api, HERE) == []
    assert (await enter(api, "admin", HERE)).json()["code"] == "QUICK_LOGIN_OFF"


async def test_signs_in_here_and_nowhere_else(api, monkeypatch):
    monkeypatch.setattr(settings, "QUICK_LOGIN", True)
    assert {"admin", "cashier", "barista"} <= set(await names(api, HERE))
    data = (await enter(api, "cashier", HERE)).json()["data"]
    assert data["access_token"] and data["roles"] == ["CASH"]
    for headers in ({"Host": "localhost:8081"}, HERE | {"X-From-This-Computer": ""}, HERE | {"Host": "192.168.1.5:8081"}, HERE | {"Host": "evil.example"}):
        assert await names(api, headers) == []
        assert (await enter(api, "admin", headers)).status_code == 403
    assert (await enter(api, "nobody", HERE)).status_code == 401


async def test_suspended_people_stay_out(api, monkeypatch):
    monkeypatch.setattr(settings, "QUICK_LOGIN", True)
    users = {u["login_name"]: u["id"] for u in await api.get("/users?page_size=50")}
    await api.post(f"/users/{users['server']}/disable", body={"reason": "left"})
    assert "server" not in await names(api, HERE)
    assert (await enter(api, "server", HERE)).status_code == 401
