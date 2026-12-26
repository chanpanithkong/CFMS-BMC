"""
Staff alerts by Telegram, webhook, SMS and email (INT-05, SEC-30).

Alerts are the same notifications staff see under the bell. Each message is written to the delivery log first and marked
"sending" before it leaves, so a restart never sends it twice. Failed messages are tried again a few times.
"""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate
import hashlib
import hmac
import ipaddress
import json
import re
import smtplib
import socket
import ssl
from typing import Any
from urllib.parse import urlsplit
import uuid

from cryptography.fernet import Fernet, InvalidToken
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.exceptions import AppError
from app.models.iam_mnu_prc import MessageChannel, MessageDelivery, Notification, Outlet

KINDS = ("telegram", "webhook", "sms", "email")
CATEGORIES = ("inventory", "payment", "kitchen", "cash", "pickup", "system")
DEFAULT_CATEGORIES = ["inventory", "payment", "cash", "system"]
RETRY_MINUTES = (1, 5, 15, 60)
TIMEOUT = 15.0
MAX_RECIPIENTS = 20

PHONE = re.compile(r"^\+[1-9]\d{7,14}$")
EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
CHAT = re.compile(r"^(-?\d{3,20}|@[A-Za-z]\w{4,31})$")
BOT_TOKEN = re.compile(r"^\d{5,15}:[\w-]{30,}$")
HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

# A saved key belongs to the service it was entered for; when one of these changes it must be entered again.
SERVICE_FIELDS = {"telegram": (), "webhook": ("url",), "sms": ("provider", "url", "account_sid"), "email": ("host", "port", "security", "username")}


class DeliveryError(Exception):
    """A message was not accepted. The text is shown to staff and never contains keys."""

    def __init__(self, text: str, permanent: bool = False) -> None:
        super().__init__(text)
        self.permanent = permanent


# ─── Keys ──────────────────────────────────────────────────────────────────

def _cipher() -> Fernet:
    source = settings.MESSAGING_SECRET_KEY or settings.JWT_SECRET_KEY
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"message-channels:{source}".encode()).digest()))


def encrypt_secret(value: str) -> str:
    return _cipher().encrypt(value.encode()).decode()


def decrypt_secret(channel: MessageChannel) -> str:
    if not channel.secret_encrypted:
        return ""
    try:
        return _cipher().decrypt(channel.secret_encrypted.encode()).decode()
    except InvalidToken as exc:
        raise DeliveryError("The saved key cannot be read on this server. Enter it again.", permanent=True) from exc


# ─── Settings ──────────────────────────────────────────────────────────────

def _bad(text: str) -> AppError:
    return AppError(422, "INVALID_CHANNEL_SETTINGS", text)


def _texts(value: Any, pattern: re.Pattern[str], what: str) -> list[str]:
    parts = value if isinstance(value, list) else re.split(r"[,;\n]", str(value or ""))
    found = list(dict.fromkeys(str(p).strip() for p in parts if str(p).strip()))
    if not found:
        raise _bad(f"Enter at least one {what}.")
    if len(found) > MAX_RECIPIENTS:
        raise _bad(f"Use at most {MAX_RECIPIENTS} recipients.")
    for item in found:
        if not pattern.match(item):
            raise _bad(f"'{item[:60]}' is not a valid {what}.")
    return found


def _url(value: Any) -> str:
    url = str(value or "").strip()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or len(url) > 300:
        raise _bad("Enter a full web address that starts with https://.")
    return url


def clean_config(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Only known fields, checked, so a typing error shows up on saving and not at the first alert."""
    if kind == "telegram":
        return {"chat_ids": _texts(raw.get("chat_ids"), CHAT, "chat ID (a number such as -1001234567890, or @channelname)")}
    if kind == "webhook":
        return {"url": _url(raw.get("url"))}
    if kind == "sms":
        provider = str(raw.get("provider") or "twilio")
        numbers = _texts(raw.get("to_numbers"), PHONE, "phone number with country code, such as +85512345678")
        sender = str(raw.get("sender") or "").strip()[:40]
        if provider == "twilio":
            sid = str(raw.get("account_sid") or "").strip()
            if not re.match(r"^AC[0-9a-fA-F]{32}$", sid):
                raise _bad("The Twilio Account SID starts with AC and has 34 characters.")
            if not sender:
                raise _bad("Enter the Twilio number or sender name.")
            return {"provider": provider, "account_sid": sid, "sender": sender, "to_numbers": numbers}
        if provider != "http":
            raise _bad("Choose Twilio or another SMS gateway.")
        fields = {}
        for key, default in (("to_field", "to"), ("text_field", "text"), ("sender_field", "sender")):
            fields[key] = str(raw.get(key) or default).strip()
            if not re.match(r"^\w{1,40}$", fields[key]):
                raise _bad("Field names may only contain letters, digits and _.")
        return {"provider": provider, "url": _url(raw.get("url")), "sender": sender, "to_numbers": numbers, **fields}
    if kind == "email":
        host, security = str(raw.get("host") or "").strip(), str(raw.get("security") or "starttls")
        if not HOST.match(host):
            raise _bad("Enter the mail server, such as smtp.example.com.")
        if security not in {"starttls", "ssl", "none"}:
            raise _bad("Choose STARTTLS, SSL or no encryption.")
        try:
            port = int(raw.get("port") or 587)
        except (TypeError, ValueError):
            port = 0
        if not 1 <= port <= 65535:
            raise _bad("The port is a number from 1 to 65535.")
        username = str(raw.get("username") or "").strip()[:200]
        if username and security == "none":
            raise _bad("A password is only sent over an encrypted connection. Choose STARTTLS or SSL.")
        sender = _texts(raw.get("from_address"), EMAIL, "sender email address")[0]
        return {"host": host, "port": port, "security": security, "username": username, "from_address": sender, "recipients": _texts(raw.get("recipients"), EMAIL, "email address")}
    raise AppError(404, "NOT_FOUND", "Unknown message channel.")


def _needs_secret(kind: str, config: dict[str, Any]) -> bool:
    return kind != "email" or bool(config.get("username"))


def apply_settings(channel: MessageChannel, payload: dict[str, Any], now: datetime) -> None:
    kind = channel.kind
    config = clean_config(kind, payload.get("config") or {})
    secret = str(payload.get("secret") or "").strip()
    before = channel.config or {}
    if not secret and channel.secret_encrypted and any(before.get(f) != config.get(f) for f in SERVICE_FIELDS[kind]):
        if _needs_secret(kind, config):
            raise AppError(422, "SECRET_REQUIRED", "The service changed, so enter its key or password again.")
        channel.secret_encrypted = None
    if secret:
        if kind == "telegram" and not BOT_TOKEN.match(secret):
            raise _bad("This does not look like a bot token. Copy the whole token from @BotFather.")
        if kind == "webhook" and len(secret) < 16:
            raise _bad("The signing key needs at least 16 characters.")
        channel.secret_encrypted = encrypt_secret(secret)
    enabled = bool(payload.get("enabled"))
    if enabled and _needs_secret(kind, config) and not channel.secret_encrypted:
        raise AppError(422, "SECRET_REQUIRED", "Enter the key or password before switching this channel on.")
    categories = payload.get("categories", DEFAULT_CATEGORIES)
    if not isinstance(categories, list) or any(c not in CATEGORIES for c in categories):
        raise _bad("Unknown alert type.")
    if enabled and not categories:
        raise _bad("Choose at least one alert type.")
    if enabled and not channel.enabled:
        channel.active_from = now
    channel.enabled, channel.config, channel.categories = enabled, config, [c for c in CATEGORIES if c in categories]


def describe(kind: str, channel: MessageChannel | None) -> dict[str, Any]:
    """What the settings screen may know. The key itself never leaves the server."""
    return {
        "kind": kind,
        "enabled": bool(channel and channel.enabled),
        "config": channel.config if channel else {},
        "categories": channel.categories if channel else DEFAULT_CATEGORIES,
        "has_secret": bool(channel and channel.secret_encrypted),
    }


def recipients(channel: MessageChannel) -> list[str]:
    c = channel.config or {}
    # One email to everybody would show them each other's address, so each recipient gets their own.
    return {"telegram": c.get("chat_ids"), "webhook": [c.get("url")], "sms": c.get("to_numbers"), "email": c.get("recipients")}[channel.kind] or []


# ─── Sending ───────────────────────────────────────────────────────────────

def http_client() -> httpx.AsyncClient:
    # Redirects are not followed: a key must not travel on to another address.
    return httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)


async def _refuse_own_server(url: str) -> None:
    """A webhook may reach the café's network, but not this server itself or a cloud metadata address."""
    parts = urlsplit(url)
    try:
        found = await asyncio.get_running_loop().getaddrinfo(parts.hostname, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise DeliveryError("The address was not found.") from exc
    for entry in found:
        ip = ipaddress.ip_address(entry[4][0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise DeliveryError("This address is not allowed.", permanent=True)


async def _post(url: str, **kw: Any) -> httpx.Response:
    try:
        async with http_client() as client:
            response = await client.post(url, **kw)
    except httpx.TimeoutException as exc:
        raise DeliveryError("The service did not answer in time.") from exc
    except httpx.HTTPError as exc:
        # The exception text can contain the address with the bot token.
        raise DeliveryError("The service could not be reached.") from exc
    code = response.status_code
    if 200 <= code < 300:
        return response
    if code in {401, 403}:
        raise DeliveryError(f"The service refused the key or the recipient (HTTP {code}).", permanent=True)
    if code == 429 or code >= 500:
        raise DeliveryError(f"The service is busy or down (HTTP {code}).")
    raise DeliveryError(f"The service rejected the message (HTTP {code}). Check the settings.", permanent=True)


async def _send_webhook(config: dict, secret: str, message: MessageDelivery) -> None:
    await _refuse_own_server(config["url"])
    body = json.dumps(
        {"id": str(message.id), "category": message.category, "title": message.subject, "message": message.body, "created_at": message.created_at.isoformat()},
        ensure_ascii=False,
    ).encode()
    stamp = str(int(datetime.now(timezone.utc).timestamp()))
    signature = hmac.new(secret.encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    await _post(
        config["url"], content=body,
        headers={"Content-Type": "application/json", "X-CFMS-Delivery": str(message.id), "X-CFMS-Timestamp": stamp, "X-CFMS-Signature": f"sha256={signature}"},
    )


async def _send_sms(config: dict, secret: str, message: MessageDelivery) -> None:
    text = f"{message.subject}\n{message.body}".strip()[:320]
    if config["provider"] == "twilio":
        sid = config["account_sid"]
        await _post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", auth=(sid, secret), data={"To": message.recipient, "From": config["sender"], "Body": text}
        )
        return
    await _refuse_own_server(config["url"])
    data = {config["to_field"]: message.recipient, config["text_field"]: text}
    if config.get("sender"):
        data[config["sender_field"]] = config["sender"]
    await _post(config["url"], json=data, headers={"Authorization": f"Bearer {secret}"})


def _smtp_send(config: dict, secret: str, mail: EmailMessage) -> None:
    context = ssl.create_default_context()
    if config["security"] == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(config["host"], config["port"], timeout=TIMEOUT, context=context)
    else:
        server = smtplib.SMTP(config["host"], config["port"], timeout=TIMEOUT)
    with server:
        if config["security"] == "starttls":
            server.starttls(context=context)
        if config["username"]:
            server.login(config["username"], secret)
        server.send_message(mail)


async def _send_email(config: dict, secret: str, message: MessageDelivery) -> None:
    mail = EmailMessage()
    mail["Subject"] = " ".join(message.subject.split())
    mail["From"], mail["To"], mail["Date"] = config["from_address"], message.recipient, formatdate(localtime=False)
    mail["Message-ID"] = f"<{message.id}@{config['from_address'].rsplit('@', 1)[1]}>"
    mail.set_content(message.body or message.subject)
    try:
        await asyncio.to_thread(_smtp_send, config, secret, mail)
    except smtplib.SMTPAuthenticationError as exc:
        raise DeliveryError("The mail server refused the user name or password.", permanent=True) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise DeliveryError("The mail server refused the recipient.", permanent=True) from exc
    except ssl.SSLError as exc:
        raise DeliveryError("The encrypted connection failed. Check the port and encryption.", permanent=True) from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise DeliveryError("The mail server could not be reached or refused the message.") from exc


async def send(channel: MessageChannel, message: MessageDelivery) -> None:
    if not settings.MESSAGING_ENABLED:
        raise DeliveryError("Sending is switched off on this server (MESSAGING_ENABLED=false).", permanent=True)
    config, secret = channel.config or {}, decrypt_secret(channel)
    if channel.kind == "telegram":
        text = f"{message.subject}\n{message.body}".strip()[:4000]
        await _post(f"https://api.telegram.org/bot{secret}/sendMessage", json={"chat_id": message.recipient, "text": text})
    elif channel.kind == "webhook":
        await _send_webhook(config, secret, message)
    elif channel.kind == "sms":
        await _send_sms(config, secret, message)
    else:
        await _send_email(config, secret, message)


async def _deliver(db: AsyncSession, channel: MessageChannel, message: MessageDelivery, retry: bool) -> None:
    """The row is saved as "sending" before the message leaves."""
    message.status, message.attempts = "sending", message.attempts + 1
    await db.commit()
    now = datetime.now(timezone.utc)
    try:
        await send(channel, message)
        message.status, message.sent_at, message.error = "sent", now, None
    except Exception as exc:  # noqa: BLE001 - any failure belongs in the log, one bad message must not stop the others
        known = isinstance(exc, DeliveryError)
        message.error = str(exc)[:300] if known else "The message could not be sent."
        if retry and message.attempts <= len(RETRY_MINUTES) and not (known and exc.permanent):
            message.status, message.next_attempt_at = "queued", now + timedelta(minutes=RETRY_MINUTES[message.attempts - 1])
        else:
            message.status = "failed"
    await db.commit()


async def send_test(db: AsyncSession, channel: MessageChannel, actor_id: uuid.UUID) -> list[MessageDelivery]:
    sent = []
    for recipient in recipients(channel):
        message = MessageDelivery(
            tenant_id=channel.tenant_id, created_by=actor_id, kind=channel.kind, recipient=recipient, category="test", subject="Test message",
            body="This channel is connected to your café system.", attempts=0, status="queued",
        )
        db.add(message)
        await db.flush()
        await _deliver(db, channel, message, retry=False)
        sent.append(message)
    return sent


async def _queue_alerts(db: AsyncSession, channels: list[MessageChannel], now: datetime) -> None:
    codes = dict((await db.execute(select(Outlet.id, Outlet.code))).tuples().all())
    for ch in channels:
        if ch.active_from is None or not ch.categories:
            continue
        # Alerts for one person stay under that person's bell.
        fresh = (
            await db.execute(
                select(Notification)
                .where(
                    Notification.tenant_id == ch.tenant_id, Notification.user_id.is_(None), Notification.category.in_(ch.categories),
                    Notification.created_at >= max(_utc(ch.active_from), now - timedelta(days=1)),
                    ~select(MessageDelivery.id).where(MessageDelivery.notification_id == Notification.id, MessageDelivery.kind == ch.kind).exists(),
                )
                .order_by(Notification.created_at)
                .limit(100)
            )
        ).scalars().all()
        for n in fresh:
            prefix = f"[{codes[n.outlet_id]}] " if n.outlet_id in codes else ""
            for recipient in recipients(ch):
                db.add(
                    MessageDelivery(tenant_id=ch.tenant_id, notification_id=n.id, kind=ch.kind, recipient=recipient, category=n.category, subject=f"{prefix}{n.title}"[:300], body=n.message, next_attempt_at=now)
                )
    await db.commit()


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


async def run_messaging(sessions: async_sessionmaker[AsyncSession], now: datetime | None = None) -> int:
    """Queue new alerts for every channel that is on, then send what is due. Returns the number of messages tried."""
    if not settings.MESSAGING_ENABLED:
        return 0
    now = now or datetime.now(timezone.utc)
    tried = 0
    async with sessions() as db:
        # A message cut off by a restart may have arrived: it is reported, not repeated.
        lost = (await db.execute(select(MessageDelivery).where(MessageDelivery.status == "sending", MessageDelivery.updated_at < now - timedelta(minutes=10)))).scalars().all()
        for message in lost:
            message.status, message.error = "failed", "Interrupted while sending; it may have arrived."
        channels = list((await db.execute(select(MessageChannel).where(MessageChannel.enabled.is_(True)))).scalars())
        await _queue_alerts(db, channels, now)
        by_key = {(c.tenant_id, c.kind): c for c in channels}
        while tried < 100:
            message = (
                await db.execute(
                    select(MessageDelivery)
                    .where(MessageDelivery.status == "queued", MessageDelivery.next_attempt_at <= now)
                    .order_by(MessageDelivery.next_attempt_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if message is None:
                break
            tried += 1
            channel = by_key.get((message.tenant_id, message.kind))
            if channel is None or message.recipient not in recipients(channel):
                message.status, message.error = "failed", "The channel was switched off or the recipient was removed."
                await db.commit()
                continue
            await _deliver(db, channel, message, retry=True)
        await db.commit()
    return tried
