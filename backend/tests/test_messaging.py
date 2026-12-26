"""INT-05 / SEC-30: staff alerts by Telegram, webhook, SMS and email."""
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models.iam_mnu_prc import MessageChannel, MessageDelivery, Notification
from app.services import messaging

pytestmark = pytest.mark.asyncio
TOKEN = "123456789:" + "x" * 35
TELEGRAM = {"enabled": True, "secret": TOKEN, "config": {"chat_ids": "-1001234567890"}, "categories": ["inventory"]}


@pytest.fixture
def net(monkeypatch):
    """Records what would leave the server and answers with the chosen status."""
    calls: list[httpx.Request] = []
    state = {"status": 200}

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if state["status"] == 0:
            raise httpx.ConnectError(f"cannot reach {request.url}")
        return httpx.Response(state["status"])

    async def resolves(url: str) -> None:
        return None

    monkeypatch.setattr(messaging, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(messaging, "_refuse_own_server", resolves)
    return calls, state


async def alert(api, category="inventory", **extra):
    async with api.sessions() as db:
        tenant = (await db.execute(select(Notification.tenant_id).limit(1))).scalar_one()
        db.add(Notification(tenant_id=tenant, category=category, title="Low stock: Beans", message="100 g left", **extra))
        await db.commit()


async def log(api):
    async with api.sessions() as db:
        return (await db.execute(select(MessageDelivery).order_by(MessageDelivery.created_at))).scalars().all()


async def test_alert_goes_out_once_and_only_new_ones(api, net):
    calls, _ = net
    await alert(api)
    await api.call("PUT", "/settings/message-channels/telegram", json=TELEGRAM)
    assert await messaging.run_messaging(api.sessions) == 0, "alerts from before are not sent"
    await alert(api)
    await alert(api, category="payment")
    assert await messaging.run_messaging(api.sessions) == 1
    assert await messaging.run_messaging(api.sessions) == 0
    assert len(calls) == 1 and str(calls[0].url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert json.loads(calls[0].content)["chat_id"] == "-1001234567890"
    assert [m.status for m in await log(api)] == ["sent"]


async def test_key_is_encrypted_and_never_shown(api, net):
    saved = await api.call("PUT", "/settings/message-channels/telegram", json=TELEGRAM)
    assert saved["has_secret"] is True
    pages = [await api.get(p) for p in ("/settings/message-channels", "/audit-events?page_size=20")]
    assert TOKEN not in json.dumps(pages)
    async with api.sessions() as db:
        assert TOKEN not in (await db.execute(select(MessageChannel.secret_encrypted))).scalar_one()


async def test_failed_message_is_retried_then_given_up(api, net):
    calls, state = net
    state["status"] = 0
    await api.call("PUT", "/settings/message-channels/telegram", json=TELEGRAM)
    await alert(api)
    now = datetime.now(timezone.utc)
    for _ in range(8):
        await messaging.run_messaging(api.sessions, now)
        now += timedelta(hours=2)
    message = (await log(api))[0]
    assert len(calls) == 5 and message.status == "failed"
    assert TOKEN not in message.error
    # A refused key is not tried again
    state["status"] = 401
    await alert(api)
    await messaging.run_messaging(api.sessions)
    assert (await log(api))[-1].status == "failed" and len(calls) == 6


async def test_interrupted_message_is_reported_not_repeated(api, net):
    calls, _ = net
    await api.call("PUT", "/settings/message-channels/telegram", json=TELEGRAM)
    await alert(api)
    await messaging.run_messaging(api.sessions)
    async with api.sessions() as db:
        await db.execute(update(MessageDelivery).values(status="sending", updated_at=datetime.now(timezone.utc) - timedelta(hours=1)))
        await db.commit()
    await messaging.run_messaging(api.sessions)
    assert (await log(api))[0].status == "failed" and len(calls) == 1


async def test_webhook_is_signed(api, net):
    calls, _ = net
    key = "a-long-signing-key"
    await api.call("PUT", "/settings/message-channels/webhook", json={"enabled": True, "secret": key, "config": {"url": "https://hooks.example.com/cafe"}})
    result = await api.post("/settings/message-channels/webhook/test")
    assert result[0]["status"] == "sent"
    sent = calls[0]
    expected = hmac.new(key.encode(), sent.headers["X-CFMS-Timestamp"].encode() + b"." + sent.content, hashlib.sha256).hexdigest()
    assert sent.headers["X-CFMS-Signature"] == f"sha256={expected}"
    # The key stays with the address it was entered for
    await api.call("PUT", "/settings/message-channels/webhook", status=422, json={"enabled": True, "config": {"url": "https://other.example.com/"}})


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/x", "http://localhost/x", "http://169.254.169.254/latest", "http://[::1]/x", "http://[::ffff:127.0.0.1]/x"])
async def test_webhook_cannot_reach_the_server_itself(url):
    with pytest.raises(messaging.DeliveryError):
        await messaging._refuse_own_server(url)


async def test_sms_by_twilio_and_by_gateway(api, net):
    calls, _ = net
    sid = "AC" + "0" * 32
    numbers = "+85512345678, +85598765432"
    await api.call("PUT", "/settings/message-channels/sms", json={"enabled": True, "secret": "k" * 32, "config": {"provider": "twilio", "account_sid": sid, "sender": "+15005550006", "to_numbers": numbers}})
    assert [r["status"] for r in await api.post("/settings/message-channels/sms/test")] == ["sent", "sent"]
    assert sid in str(calls[0].url) and b"To=%2B85512345678" in calls[0].content
    await api.call(
        "PUT", "/settings/message-channels/sms",
        json={"enabled": True, "secret": "gateway-key", "config": {"provider": "http", "url": "https://sms.example.com/send", "to_numbers": "+85512345678", "text_field": "content"}},
    )
    await api.post("/settings/message-channels/sms/test")
    assert calls[-1].headers["Authorization"] == "Bearer gateway-key" and "content" in json.loads(calls[-1].content)


async def test_email(api, monkeypatch):
    mails = []
    monkeypatch.setattr(messaging, "_smtp_send", lambda config, secret, mail: mails.append((config, secret, mail)))
    config = {"host": "smtp.example.com", "port": 587, "security": "starttls", "username": "cafe", "from_address": "cafe@example.com", "recipients": "a@example.com, b@example.com"}
    await api.call("PUT", "/settings/message-channels/email", json={"enabled": True, "secret": "pw", "config": config})
    await api.post("/settings/message-channels/email/test")
    assert [m[2]["To"] for m in mails] == ["a@example.com", "b@example.com"] and mails[0][1] == "pw"
    await api.call("PUT", "/settings/message-channels/email", status=422, json={"enabled": True, "secret": "pw", "config": config | {"security": "none"}})


async def test_nothing_leaves_a_restored_copy(api, net, monkeypatch):
    calls, _ = net
    await api.call("PUT", "/settings/message-channels/telegram", json=TELEGRAM)
    await alert(api)
    monkeypatch.setattr(settings, "MESSAGING_ENABLED", False)
    assert await messaging.run_messaging(api.sessions) == 0
    assert (await api.post("/settings/message-channels/telegram/test"))[0]["status"] == "failed"
    assert calls == []


async def test_only_administrators_see_the_settings(api, net):
    for method, path in (("GET", ""), ("PUT", "/telegram"), ("POST", "/telegram/test")):
        await api.call(method, f"/settings/message-channels{path}", "cashier", status=403, json=TELEGRAM)
    await api.call("GET", "/settings/message-deliveries", "cashier", status=403)


@pytest.mark.parametrize("kind,config", [
    ("telegram", {"chat_ids": "my group"}), ("webhook", {"url": "ftp://x"}), ("sms", {"provider": "twilio", "to_numbers": "012345678"}),
    ("email", {"host": "smtp.example.com", "from_address": "cafe", "recipients": "a@example.com"}),
])
async def test_typing_errors_are_refused(api, kind, config):
    await api.call("PUT", f"/settings/message-channels/{kind}", status=422, json={"enabled": False, "config": config})
