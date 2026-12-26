"""Quick sign-in with a PIN on a shared tablet (SEC-08, SEC-10).

A PIN is short, so it never stands alone: it works only on a device where the same person has signed in with the
password before, a few wrong tries switch it off until the password is used, and roles that need a second factor
(SEC-09) cannot have one.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import AppError
from app.core.rbac import ROLE_DEFINITIONS
from app.core.security import hash_password, verify_password
from app.models.iam_mnu_prc import Grant, PinDevice, User, UserPin
from app.services.common import record_audit_event

PIN_LENGTH = 4
MAX_PIN_ATTEMPTS = 5
SECOND_FACTOR_ROLES = {r["code"] for r in ROLE_DEFINITIONS if r["requires_2fa_for_admin"]}
_DIGITS = "01234567890"


def _peppered(user_id: uuid.UUID, pin: str) -> str:
    """A copy of the database alone is not enough to find a four digit PIN."""
    return hmac.new(settings.JWT_SECRET_KEY.encode(), f"pin:{user_id}:{pin}".encode(), hashlib.sha256).hexdigest()


def hash_device_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def check_pin_strength(pin: str) -> None:
    if len(pin) != PIN_LENGTH or not (pin.isascii() and pin.isdigit()):
        raise AppError(422, "PIN_FORMAT", f"The PIN needs exactly {PIN_LENGTH} digits.")
    if len(set(pin)) == 1 or pin in _DIGITS or pin in _DIGITS[::-1] or pin[:2] == pin[2:]:
        raise AppError(422, "WEAK_PIN", "This PIN is too easy to guess.")


async def people_who_may_use_a_pin(db: AsyncSession, users: list[User]) -> list[User]:
    """Checked at every use, because roles and second factors change after a PIN was set."""
    now = datetime.now(timezone.utc)
    grants = (
        await db.execute(select(Grant).where(Grant.user_id.in_([u.id for u in users]), Grant.active.is_(True)))
    ).scalars().all() if users else []
    roles: dict[uuid.UUID, set[str]] = {}
    for g in grants:
        # A grant that starts later already counts; one that ended does not
        until = g.valid_until if g.valid_until is None or g.valid_until.tzinfo else g.valid_until.replace(tzinfo=timezone.utc)
        if until is None or now < until:
            roles.setdefault(g.user_id, set()).add(g.role_code)
    return [u for u in users if u.enabled and not u.mfa_enabled and roles.get(u.id) and not roles[u.id] & SECOND_FACTOR_ROLES]


async def pin_state(db: AsyncSession, user: User) -> dict[str, bool]:
    row = (await db.execute(select(UserPin.id).where(UserPin.user_id == user.id))).first()
    return {"set": row is not None, "allowed": bool(await people_who_may_use_a_pin(db, [user]))}


async def save_pin(db: AsyncSession, user: User, pin: str) -> None:
    check_pin_strength(pin)
    if not await people_who_may_use_a_pin(db, [user]):
        raise AppError(403, "PIN_NOT_ALLOWED", "This account signs in with its password, because it needs a second factor (SEC-09).")
    row = (await db.execute(select(UserPin).where(UserPin.user_id == user.id))).scalar_one_or_none()
    if row is None:
        row = UserPin(tenant_id=user.tenant_id, created_by=user.id, user_id=user.id, pin_hash="")
        db.add(row)
    row.pin_hash = hash_password(_peppered(user.id, pin))
    row.failed_attempts = 0
    await record_audit_event(db, user.tenant_id, user.login_name, "PIN_SET", str(user.id), {"set": True})


async def remove_pin(db: AsyncSession, user: User) -> None:
    await db.execute(delete(PinDevice).where(PinDevice.user_id == user.id))
    await db.execute(delete(UserPin).where(UserPin.user_id == user.id))
    await record_audit_event(db, user.tenant_id, user.login_name, "PIN_REMOVED", str(user.id), {"removed": True})


async def password_was_used(db: AsyncSession, user: User) -> bool:
    """The password switches a blocked PIN on again. Tells whether the person has a PIN."""
    row = (await db.execute(select(UserPin).where(UserPin.user_id == user.id))).scalar_one_or_none()
    if row is not None:
        row.failed_attempts = 0
    return row is not None


async def verify_pin(db: AsyncSession, user: User, pin: str) -> None:
    """Counts a wrong PIN and saves the count before it refuses."""
    # The row is held, so tries sent at the same time are counted one by one
    row = (
        await db.execute(select(UserPin).where(UserPin.user_id == user.id).with_for_update().execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if row is None or not await people_who_may_use_a_pin(db, [user]):
        raise AppError(403, "PIN_NOT_ALLOWED", "Sign in with your password.")
    if row.failed_attempts >= MAX_PIN_ATTEMPTS:
        raise AppError(423, "PIN_BLOCKED", "Too many wrong PINs. Sign in with your password.")
    if verify_password(_peppered(user.id, pin), row.pin_hash):
        row.failed_attempts = 0
        return
    row.failed_attempts += 1
    left = MAX_PIN_ATTEMPTS - row.failed_attempts
    await record_audit_event(db, user.tenant_id, user.login_name, "PIN_FAILED" if left else "PIN_BLOCKED", str(user.id), {"attempts": row.failed_attempts})
    await db.commit()
    if not left:
        raise AppError(423, "PIN_BLOCKED", "Too many wrong PINs. Sign in with your password.")
    raise AppError(400, "INVALID_PIN", "The PIN is not correct.", details={"tries_left": left})


async def trust_device(db: AsyncSession, user: User, raw_token: str | None) -> str:
    """Remembers that this person used the password on this device. Several people share one device token."""
    known = bool(raw_token) and (
        await db.execute(select(PinDevice.id).where(PinDevice.device_hash == hash_device_token(str(raw_token)), PinDevice.tenant_id == user.tenant_id).limit(1))
    ).first() is not None
    # Only a token made here is accepted, never one that the caller invented
    token = str(raw_token) if known else secrets.token_urlsafe(32)
    row = (await db.execute(select(PinDevice).where(PinDevice.device_hash == hash_device_token(token), PinDevice.user_id == user.id))).scalar_one_or_none()
    if row is None:
        db.add(PinDevice(tenant_id=user.tenant_id, created_by=user.id, user_id=user.id, device_hash=hash_device_token(token)))
    return token


async def people_on_device(db: AsyncSession, raw_token: str) -> list[tuple[User, bool]]:
    """The people who may use a PIN on this device, and whether their PIN is blocked."""
    rows = (
        await db.execute(
            select(User, UserPin.failed_attempts)
            .join(PinDevice, PinDevice.user_id == User.id)
            .join(UserPin, UserPin.user_id == User.id)
            .where(PinDevice.device_hash == hash_device_token(raw_token))
            .order_by(User.full_name)
        )
    ).all() if raw_token else []
    allowed = {u.id for u in await people_who_may_use_a_pin(db, [u for u, _ in rows])}
    return [(u, failed >= MAX_PIN_ATTEMPTS) for u, failed in rows if u.id in allowed]
