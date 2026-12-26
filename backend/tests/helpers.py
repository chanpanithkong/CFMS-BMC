"""A small client for the acceptance tests: logs in by role, checks the status code, and offers the common till steps."""
from typing import Any

from httpx import AsyncClient, Response

from app.services.provider_signature import sign_event

SEED_PASSWORD = "Admin@2026!"


async def choose_own_password(api: "Api", name: str, temporary: str, own: str) -> dict:
    r = await api.client.post("/api/v1/auth/login", json={"login_name": name, "password": temporary})
    assert r.status_code == 200 and r.json()["data"]["password_change_required"], r.text
    assert "access_token" not in r.json()["data"]
    done = await api.client.post("/api/v1/auth/first-password", json={"change_token": r.json()["data"]["change_token"], "new_password": own})
    assert done.status_code == 200, done.text
    return done.json()["data"]


class Api:
    def __init__(self, client: AsyncClient, sessions: Any) -> None:
        self.client = client
        self.sessions = sessions
        self.logins: dict[str, dict] = {}
        self.outlet: str | None = None
        self._catalog: dict[str, list[dict]] = {}

    async def login(self, name: str, password: str = SEED_PASSWORD, **extra: Any) -> dict:
        r = await self.client.post("/api/v1/auth/login", json={"login_name": name, "password": password, **extra})
        assert r.status_code == 200, r.text
        self.logins[name] = r.json()["data"]
        if self.outlet is None:
            admin = self.logins[name]
            self.outlet = next(o["id"] for o in admin["outlets"] if o["code"] == "PP01")
        return self.logins[name]

    async def outlet_id(self, code: str) -> str:
        if "admin" not in self.logins:
            await self.login("admin")
        return next(o["id"] for o in self.logins["admin"]["outlets"] if o["code"] == code)

    async def raw(self, method: str, path: str, who: str = "admin", outlet: str | None = None, headers: dict | None = None, **kw: Any) -> Response:
        if who not in self.logins:
            await self.login(who)
        h = {"Authorization": f"Bearer {self.logins[who]['access_token']}", **(headers or {})}
        target = outlet or self.outlet
        if target:
            h["X-Outlet-Id"] = target
        return await self.client.request(method, f"/api/v1{path}", headers=h, **kw)

    async def call(self, method: str, path: str, who: str = "admin", status: int | tuple = (200, 201), code: str | None = None, **kw: Any) -> Any:
        r = await self.raw(method, path, who, **kw)
        wanted = status if isinstance(status, tuple) else (status,)
        assert r.status_code in wanted, f"{method} {path} as {who}: {r.status_code} {r.text}"
        body = r.json()
        if code:
            assert body["code"] == code, body
        if r.status_code >= 400:
            return body
        return body["items"] if "items" in body else body["data"]

    async def get(self, path: str, who: str = "admin", **kw: Any) -> Any:
        return await self.call("GET", path, who, **kw)

    async def post(self, path: str, who: str = "admin", body: dict | None = None, **kw: Any) -> Any:
        return await self.call("POST", path, who, json=body or {}, **kw)

    async def patch(self, path: str, who: str = "admin", body: dict | None = None, **kw: Any) -> Any:
        return await self.call("PATCH", path, who, json=body or {}, **kw)

    async def refuse(self, method: str, path: str, status: int, code: str, who: str = "admin", body: dict | None = None, **kw: Any) -> dict:
        return await self.call(method, path, who, status=status, code=code, json=body or {}, **kw)

    # ── menu ────────────────────────────────────────────────────────────────

    async def item(self, sku: str, channel: str = "takeaway") -> dict:
        if channel not in self._catalog:
            self._catalog[channel] = await self.get(f"/menu/catalog?channel={channel}")
        return next(i for i in self._catalog[channel] if i["sku"] == sku)

    async def variant(self, sku: str, size: str | None = None) -> dict:
        variants = (await self.item(sku))["variants"]
        return next(v for v in variants if size is None or v["size_code"] == size)

    async def option(self, sku: str, code: str) -> dict:
        for group in (await self.item(sku))["modifier_groups"]:
            for option in group["options"]:
                if option["option_code"] == code:
                    return option
        raise AssertionError(f"no option {code} on {sku}")

    # ── orders ──────────────────────────────────────────────────────────────

    async def open_order(self, channel: str = "takeaway", who: str = "cashier", **body: Any) -> dict:
        if channel == "delivery":
            body.setdefault("delivery_meta", {"address": "St. 63", "phone": "+855 12 000 111"})
        return await self.post("/orders/open", who, {"channel": channel, **body})

    async def add(self, order: dict, sku: str, size: str | None = None, options: tuple = (), qty: float = 1, who: str = "cashier", **body: Any) -> dict:
        variant = await self.variant(sku, size)
        ids = [(await self.option(sku, code))["id"] for code in options]
        return await self.post("/order-lines/add", who, {"order_id": order["id"], "variant_id": variant["id"], "quantity": qty, "option_ids": ids, **body})

    async def check(self, order: dict, offers: bool = True) -> dict:
        return await self.post(f"/checks/{order['check']['id']}/calculate", "cashier", {"apply_offers": offers})

    async def sandwich_order(self, qty: float = 1, channel: str = "takeaway", **body: Any) -> dict:
        order = await self.open_order(channel, **body)
        await self.add(order, "MNU-SAND", qty=qty)
        return order

    async def cash(self, check_id: str, received: float, currency: str = "USD", who: str = "cashier", **kw: Any) -> dict:
        return await self.post("/tenders", who, {"check_id": check_id, "method": "cash", "currency": currency, "received": received, "auto_post": True}, **kw)

    async def qr(self, check_id: str, amount: float, ref: str, who: str = "cashier", currency: str = "USD") -> dict:
        return await self.post("/tenders", who, {"check_id": check_id, "method": "qr", "currency": currency, "received": amount, "provider_ref": ref})

    async def provider_event(self, ref: str, key: str, amount: float, currency: str = "USD", merchant: str = "ICTBMC", signature: str | None = None, **extra: Any) -> Response:
        event = {"provider_ref": ref, "event_key": key, "amount": amount, "currency": currency, "merchant_code": merchant, **extra}
        headers = {"X-Provider-Signature": signature if signature is not None else sign_event(event)}
        return await self.raw("POST", "/payment-events/ingest", "admin", headers=headers, json=event)

    async def pay(self, order: dict) -> dict:
        chk = await self.check(order)
        await self.cash(chk["id"], chk["balance_due"])
        return await self.get(f"/checks/{chk['id']}")

    async def send(self, order: dict, who: str = "cashier", **body: Any) -> dict:
        await self.post(f"/orders/{order['id']}/submit", who, body)
        return await self.get(f"/orders/{order['id']}")

    async def ticket(self, order: dict, station: str) -> dict:
        full = await self.get(f"/orders/{order['id']}")
        for t in full["tickets"]:
            detail = await self.get(f"/tickets/{t['id']}")
            if detail["station_code"] == station:
                return detail
        raise AssertionError(f"no {station} ticket")

    async def seat(self, label: str, guests: int = 2, who: str = "server", **body: Any) -> dict:
        table = await self.table(label)
        return await self.post(f"/dining-tables/{table['id']}/seat", who, {"guests": guests, **body})

    async def table(self, label: str) -> dict:
        return next(t for t in await self.get("/dining-tables") if t["label"] == label)

    async def dine_in(self, label: str, guests: int = 2) -> tuple[dict, dict]:
        session = await self.seat(label, guests)
        return session, await self.open_order("dine_in", "server", session_id=session["id"])

    # ── stock ───────────────────────────────────────────────────────────────

    async def ingredient(self, sku: str) -> dict:
        return next(i for i in await self.get(f"/ingredients?q={sku}") if i["sku"] == sku)

    async def stock(self, sku: str) -> float:
        return (await self.ingredient(sku))["available_qty"]

    async def location(self, code: str) -> dict:
        return next(loc for loc in await self.get("/locations?page_size=200") if loc["location_code"] == code)
