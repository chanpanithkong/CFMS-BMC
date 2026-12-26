"""Testing only (QUICK_LOGIN): one-click sign-in without a password, for a person at the computer that runs the system."""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import _aware, _issue_session_bundle, _log_sign_in
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models.iam_mnu_prc import Grant, User
from app.schemas.common import ok
from app.services.common import record_audit_event

router = APIRouter(tags=["M01 Auth & Account"])


def _allowed(request: Request) -> bool:
    """nginx sets the header on every request, so nobody on the network can add it. The host name keeps other web sites out."""
    host = request.headers.get("host", "").rsplit(":", 1)[0]
    return settings.QUICK_LOGIN and request.headers.get("x-from-this-computer") == "1" and host in ("localhost", "127.0.0.1")


async def _people(db: AsyncSession) -> list[User]:
    """Everybody who can work now. Whoever turned on two-factor sign-in keeps it."""
    now = datetime.now(timezone.utc)
    rows = (
        await db.execute(
            select(User, Grant).join(Grant, Grant.user_id == User.id)
            .where(User.enabled.is_(True), User.mfa_enabled.is_(False), Grant.active.is_(True))
            .order_by(User.created_at, User.login_name)
        )
    ).all()
    return list({u.id: u for u, g in rows if _aware(g.valid_from) <= now and (g.valid_until is None or now < _aware(g.valid_until))}.values())


@router.get("/auth/quick-login")
async def list_quick_logins(request: Request, db: AsyncSession = Depends(get_db)):
    if not _allowed(request):
        return ok([])
    return ok([u.login_name for u in await _people(db)])


@router.post("/auth/quick-login")
async def quick_login(request: Request, payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    if not _allowed(request):
        raise AppError(403, "QUICK_LOGIN_OFF", "Quick sign-in works only on the computer that runs the system. Sign in with your password.")
    user = next((u for u in await _people(db) if u.login_name == str(payload.get("login_name") or "")), None)
    if user is None:
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid login name or password.")
    bundle = await _issue_session_bundle(db, user, False, None, None, request)
    await _log_sign_in(db, request, user.tenant_id, user, user.login_name, "success", "Quick sign-in (testing)")
    await record_audit_event(db, user.tenant_id, user.login_name, "QUICK_LOGIN", str(user.id), {"testing": True})
    await db.commit()
    return ok(bundle)
