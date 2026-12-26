from typing import Any
import uuid

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import _count_failure, _issue_session_bundle, _log_sign_in, _refuse_if_locked, end_session_family
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user
from app.core.exceptions import AppError
from app.core.security import verify_password
from app.models.iam_mnu_prc import PinDevice
from app.schemas.common import ok
from app.services.pin_sign_in import hash_device_token, people_on_device, remove_pin, save_pin, trust_device, verify_pin

router = APIRouter(tags=["M01 Auth & Account"])


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


@router.post("/auth/pin")
async def set_own_pin(
    request: Request,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Sets or changes the PIN. The password is asked again, so an unattended screen cannot be used for it."""
    await _refuse_if_locked(db, request, ctx.user)
    if not verify_password(str(payload.get("password") or ""), ctx.user.password_hash):
        await _count_failure(db, request, ctx.user, "pin_setup_failed")
        raise AppError(400, "INVALID_PASSWORD", "The password is incorrect.")
    ctx.user.failed_attempts = 0
    await save_pin(db, ctx.user, str(payload.get("pin") or ""))
    token = await trust_device(db, ctx.user, payload.get("device_token"))
    await db.commit()
    return ok({"device_token": token})


@router.delete("/auth/pin")
async def remove_own_pin(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await remove_pin(db, ctx.user)
    await db.commit()
    return ok({"removed": True})


@router.post("/auth/pin/forget-device")
async def forget_own_device(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Takes the person off one shared device. The PIN stays for the other devices."""
    await db.execute(
        delete(PinDevice).where(PinDevice.user_id == ctx.user.id, PinDevice.device_hash == hash_device_token(str(payload.get("device_token") or "")))
    )
    await db.commit()
    return ok({"forgotten": True})


@router.post("/auth/pin/people")
async def list_people_on_device(payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    """The names for the sign-in screen. An unknown device gets an empty list, never the staff list."""
    people = await people_on_device(db, str(payload.get("device_token") or ""))
    return ok([{"id": str(u.id), "full_name": u.full_name or u.login_name, "full_name_km": u.full_name_km, "blocked": blocked} for u, blocked in people])


@router.post("/auth/pin/login")
async def sign_in_with_pin(request: Request, payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    device_token, user_id = str(payload.get("device_token") or ""), _uuid(payload.get("user_id"))
    user = next((u for u, _ in await people_on_device(db, device_token) if u.id == user_id), None)
    if user is None:
        raise AppError(401, "PIN_NOT_ALLOWED", "Sign in with your password.")
    await _refuse_if_locked(db, request, user)
    try:
        await verify_pin(db, user, str(payload.get("pin") or ""))
    except AppError as err:
        await _log_sign_in(db, request, user.tenant_id, user, user.login_name, "pin_failed", err.code)
        await db.commit()
        raise
    # The person who used this device before is signed out in the same step
    if payload.get("previous_refresh_token"):
        await end_session_family(db, str(payload["previous_refresh_token"]))
    bundle = await _issue_session_bundle(db, user, False, _uuid(payload.get("outlet_id")), None, request)
    await _log_sign_in(db, request, user.tenant_id, user, user.login_name, "success", "PIN")
    await db.commit()
    return ok(bundle)
