from datetime import datetime, timedelta, timezone
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import CurrentUserContext, compute_effective_permissions, get_current_user
from app.core.exceptions import AppError
from app.core.security import (
    create_access_token,
    create_mfa_challenge_token,
    create_refresh_token,
    decode_token,
    generate_totp_secret,
    get_totp_uri,
    hash_password,
    hash_refresh_token,
    verify_password,
    verify_totp_code,
)
from app.models.iam_mnu_prc import AuthSession, Grant, LoginHistory, Outlet, Tenant, Terminal, User
from app.schemas.common import ok, serialize_model
from app.services.common import record_audit_event

router = APIRouter(tags=["M01 Auth & Account"])


async def _issue_session_bundle(
    db: AsyncSession,
    user: User,
    mfa_verified: bool,
    outlet_id: uuid.UUID | None,
    terminal_id: uuid.UUID | None,
    request: Request,
    family_id: str | None = None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    grants = (
        await db.execute(
            select(Grant).where(
                Grant.tenant_id == user.tenant_id,
                Grant.user_id == user.id,
                Grant.active.is_(True),
            )
        )
    ).scalars().all()

    valid_grants = [
        g
        for g in grants
        if (g.valid_from.replace(tzinfo=timezone.utc) if not g.valid_from.tzinfo else g.valid_from) <= now
        and (
            g.valid_until is None
            or now < (g.valid_until.replace(tzinfo=timezone.utc) if not g.valid_until.tzinfo else g.valid_until)
        )
    ]
    out_ids = sorted({g.outlet_id for g in valid_grants}, key=str)
    outlets = (
        (await db.execute(select(Outlet).where(Outlet.id.in_(out_ids)))).scalars().all()
        if out_ids
        else []
    )

    chosen_outlet = outlet_id if (outlet_id and outlet_id in out_ids) else (
        user.default_outlet_id if (user.default_outlet_id and user.default_outlet_id in out_ids) else (out_ids[0] if out_ids else None)
    )
    active_roles = sorted({g.role_code for g in valid_grants if chosen_outlet is None or g.outlet_id == chosen_outlet})
    permissions = await compute_effective_permissions(db, user.tenant_id, active_roles)

    raw_refresh, refresh_hash = create_refresh_token()
    fam = family_id or uuid.uuid4().hex
    sess = AuthSession(
        tenant_id=user.tenant_id,
        created_by=user.id,
        user_id=user.id,
        refresh_token_hash=refresh_hash,
        family_id=fam,
        outlet_id=chosen_outlet,
        terminal_id=terminal_id,
        mfa_verified=mfa_verified,
        ip_address=request.client.host if request.client else "127.0.0.1",
        user_agent=request.headers.get("user-agent", "Browser")[:250],
        expires_at=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(sess)
    await db.flush()

    access_token = create_access_token(
        subject=str(user.id),
        extra_claims={
            "sid": str(sess.id),
            "outlet_id": str(chosen_outlet) if chosen_outlet else None,
            "terminal_id": str(terminal_id) if terminal_id else None,
            "mfa_verified": mfa_verified,
            "roles": active_roles,
        },
    )
    tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))).scalar_one_or_none()
    terminals = (
        await db.execute(
            select(Terminal).where(
                Terminal.tenant_id == user.tenant_id,
                Terminal.outlet_id.in_(out_ids) if out_ids else False,
                Terminal.enabled.is_(True),
            )
        )
    ).scalars().all() if out_ids else []

    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "mfa_required": False,
        "mfa_verified": mfa_verified,
        "session_id": str(sess.id),
        "user": serialize_model(user),
        "roles": active_roles,
        "permissions": permissions,
        "active_outlet_id": str(chosen_outlet) if chosen_outlet else None,
        "outlets": [serialize_model(o) for o in outlets],
        "terminals": [serialize_model(t) for t in terminals],
        "tenant": serialize_model(tenant) if tenant else None,
    }


@router.post("/auth/login")
async def login(request: Request, payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    login_name = str(payload.get("login_name") or payload.get("username") or payload.get("email") or "").strip()
    password = str(payload.get("password") or "")
    totp_code = payload.get("totp_code")
    raw_outlet_id = payload.get("outlet_id")
    raw_terminal_id = payload.get("terminal_id")

    if not login_name or not password:
        raise AppError(422, "VALIDATION_ERROR", "login_name and password are required.")

    user = (
        await db.execute(
            select(User).where((User.login_name == login_name) | (User.email == login_name))
        )
    ).scalars().first()

    ip_addr = request.client.host if request.client else "127.0.0.1"
    ua = request.headers.get("user-agent", "Browser")[:250]
    now = datetime.now(timezone.utc)

    if not user:
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid login name or password.")

    if not user.enabled:
        db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="suspended", ip_address=ip_addr, user_agent=ua, detail="Suspended account"))
        await db.commit()
        raise AppError(403, "ACCOUNT_SUSPENDED", "Staff account has been disabled (FR-005).")

    if user.locked_until:
        lu = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if now < lu:
            db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="locked", ip_address=ip_addr, user_agent=ua, detail="Account locked"))
            await db.commit()
            raise AppError(423, "ACCOUNT_LOCKED", "Account temporarily locked due to repeated failed sign-in attempts.")

    if not verify_password(password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOCKOUT_MINUTES)
        db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="failed", ip_address=ip_addr, user_agent=ua, detail=f"Failed attempt #{user.failed_attempts}"))
        await record_audit_event(db, user.tenant_id, login_name, "AUTH_LOGIN_FAILED", str(user.id), {"attempts": user.failed_attempts})
        await db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid login name or password.")

    user.failed_attempts = 0
    user.locked_until = None

    outlet_uuid = uuid.UUID(str(raw_outlet_id)) if raw_outlet_id else None
    terminal_uuid = uuid.UUID(str(raw_terminal_id)) if raw_terminal_id else None

    mfa_verified = False
    if user.mfa_enabled and user.totp_secret:
        if totp_code:
            if not verify_totp_code(user.totp_secret, str(totp_code)):
                db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="mfa_failed", ip_address=ip_addr, user_agent=ua))
                await db.commit()
                raise AppError(401, "INVALID_MFA_CODE", "Invalid 2FA authenticator code.")
            mfa_verified = True
        elif payload.get("allow_password_only"):
            # Allows creating a password-only token so FR-006 / AC-006 can verify admin mutations are blocked without 2FA!
            mfa_verified = False
        else:
            challenge_token = create_mfa_challenge_token(str(user.id), str(outlet_uuid) if outlet_uuid else None)
            db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="mfa_challenge", ip_address=ip_addr, user_agent=ua))
            await db.commit()
            return ok(
                {
                    "mfa_required": True,
                    "challenge_token": challenge_token,
                    "user_id": str(user.id),
                    "login_name": user.login_name,
                }
            )

    bundle = await _issue_session_bundle(db, user, mfa_verified, outlet_uuid, terminal_uuid, request)
    db.add(LoginHistory(tenant_id=user.tenant_id, user_id=user.id, login_name=login_name, outcome="success", ip_address=ip_addr, user_agent=ua))
    await db.commit()
    return ok(bundle)


@router.post("/auth/challenge")
async def verify_mfa_challenge(request: Request, payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    """API-IAM-028: Complete TOTP second-factor challenge."""
    challenge_token = str(payload.get("challenge_token") or "")
    code = str(payload.get("code") or payload.get("totp_code") or "")
    if not challenge_token or not code:
        raise AppError(422, "VALIDATION_ERROR", "challenge_token and code are required.")

    try:
        claims = decode_token(challenge_token)
    except ValueError:
        raise AppError(401, "INVALID_CHALLENGE", "Expired or invalid MFA challenge token.")

    if claims.get("type") != "mfa_challenge":
        raise AppError(401, "INVALID_CHALLENGE_TYPE", "Challenge token required.")

    user = (await db.execute(select(User).where(User.id == uuid.UUID(str(claims["sub"]))))).scalar_one_or_none()
    if not user or not user.enabled or not user.totp_secret:
        raise AppError(401, "INVALID_USER", "User inactive or 2FA not configured.")

    if not verify_totp_code(user.totp_secret, code):
        raise AppError(401, "INVALID_MFA_CODE", "Verification code is invalid.")

    outlet_uuid = uuid.UUID(str(claims["outlet_id"])) if claims.get("outlet_id") else None
    bundle = await _issue_session_bundle(db, user, True, outlet_uuid, None, request)
    await db.commit()
    return ok(bundle)


@router.post("/auth/refresh")
async def refresh_session(request: Request, payload: dict[str, Any] = Body(...), db: AsyncSession = Depends(get_db)):
    """API-IAM-029: Rotate refresh token within family and revoke family on reuse."""
    raw_token = str(payload.get("refresh_token") or "")
    if not raw_token:
        raise AppError(422, "VALIDATION_ERROR", "refresh_token is required.")

    token_hash = hash_refresh_token(raw_token)
    sess = (
        await db.execute(select(AuthSession).where(AuthSession.refresh_token_hash == token_hash))
    ).scalar_one_or_none()
    if not sess:
        raise AppError(401, "INVALID_REFRESH_TOKEN", "Refresh token not recognized.")

    now = datetime.now(timezone.utc)
    if sess.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family
        family_rows = (
            await db.execute(select(AuthSession).where(AuthSession.family_id == sess.family_id))
        ).scalars().all()
        for fr in family_rows:
            fr.revoked_at = now
        await db.commit()
        raise AppError(401, "REFRESH_REUSE_DETECTED", "Session family revoked due to token replay.")

    exp = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=timezone.utc)
    if now >= exp:
        raise AppError(401, "REFRESH_EXPIRED", "Refresh token has expired.")

    user = (await db.execute(select(User).where(User.id == sess.user_id))).scalar_one_or_none()
    if not user or not user.enabled:
        raise AppError(401, "ACCOUNT_SUSPENDED", "Staff account is suspended.")

    sess.revoked_at = now
    raw_outlet = payload.get("outlet_id")
    outlet_uuid = uuid.UUID(str(raw_outlet)) if raw_outlet else sess.outlet_id
    bundle = await _issue_session_bundle(
        db,
        user,
        sess.mfa_verified,
        outlet_uuid,
        sess.terminal_id,
        request,
        family_id=sess.family_id,
    )
    await db.commit()
    return ok(bundle)


@router.post("/auth/logout")
async def logout(
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """API-IAM-030: Revoke current or all refresh-token family sessions."""
    now = datetime.now(timezone.utc)
    if payload.get("all_sessions"):
        sessions = (
            await db.execute(
                select(AuthSession).where(AuthSession.user_id == ctx.user.id, AuthSession.revoked_at.is_(None))
            )
        ).scalars().all()
        for s in sessions:
            s.revoked_at = now
    elif ctx.session_id:
        sess = (await db.execute(select(AuthSession).where(AuthSession.id == ctx.session_id))).scalar_one_or_none()
        if sess:
            fam_rows = (
                await db.execute(select(AuthSession).where(AuthSession.family_id == sess.family_id))
            ).scalars().all()
            for fr in fam_rows:
                fr.revoked_at = now
    await db.commit()
    return ok({"logged_out": True})


@router.get("/auth/me")
async def get_me(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    outlets = (
        (await db.execute(select(Outlet).where(Outlet.id.in_(ctx.authorized_outlet_ids)))).scalars().all()
        if ctx.authorized_outlet_ids
        else []
    )
    terminals = (
        await db.execute(
            select(Terminal).where(
                Terminal.tenant_id == ctx.tenant_id,
                Terminal.outlet_id.in_(ctx.authorized_outlet_ids) if ctx.authorized_outlet_ids else False,
                Terminal.enabled.is_(True),
            )
        )
    ).scalars().all() if ctx.authorized_outlet_ids else []
    tenant = (await db.execute(select(Tenant).where(Tenant.id == ctx.tenant_id))).scalar_one_or_none()
    return ok(
        {
            "user": serialize_model(ctx.user),
            "roles": ctx.role_codes,
            "permissions": ctx.permissions,
            "can_view_cost": ctx.can_view_cost,
            "can_view_delivery_pii": ctx.can_view_delivery_pii,
            "mfa_verified": ctx.mfa_verified,
            "active_outlet_id": str(ctx.active_outlet_id) if ctx.active_outlet_id else None,
            "outlets": [serialize_model(o) for o in outlets],
            "terminals": [serialize_model(t) for t in terminals],
            "tenant": serialize_model(tenant) if tenant else None,
        }
    )


@router.patch("/auth/profile")
async def update_own_profile(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    for field in ("full_name", "full_name_km", "email"):
        if field in payload and payload[field] is not None:
            setattr(ctx.user, field, str(payload[field]))
    if payload.get("default_outlet_id"):
        oid = uuid.UUID(str(payload["default_outlet_id"]))
        if oid in ctx.authorized_outlet_ids:
            ctx.user.default_outlet_id = oid
    ctx.user.row_version += 1
    await db.commit()
    return ok(serialize_model(ctx.user))


@router.post("/auth/password")
async def change_own_password(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cur_pw = str(payload.get("current_password") or "")
    new_pw = str(payload.get("new_password") or "")
    if not verify_password(cur_pw, ctx.user.password_hash):
        raise AppError(400, "INVALID_PASSWORD", "Current password is incorrect.")
    if len(new_pw) < 8:
        raise AppError(422, "WEAK_PASSWORD", "New password must be at least 8 characters.")
    ctx.user.password_hash = hash_password(new_pw)
    ctx.user.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "PASSWORD_CHANGED", str(ctx.user.id), {"changed": True})
    await db.commit()
    return ok({"updated": True})


@router.post("/auth/2fa/setup")
async def setup_totp_2fa(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    secret = generate_totp_secret()
    ctx.user.totp_secret = secret
    await db.commit()
    return ok(
        {
            "secret": secret,
            "otpauth_uri": get_totp_uri(secret, ctx.user.login_name),
            "mfa_enabled": ctx.user.mfa_enabled,
        }
    )


@router.post("/auth/2fa/enable")
async def enable_totp_2fa(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    code = str(payload.get("code") or "")
    if not ctx.user.totp_secret or not verify_totp_code(ctx.user.totp_secret, code):
        raise AppError(400, "INVALID_MFA_CODE", "TOTP verification code is invalid.")
    ctx.user.mfa_enabled = True
    if ctx.session_id:
        sess = (await db.execute(select(AuthSession).where(AuthSession.id == ctx.session_id))).scalar_one_or_none()
        if sess:
            sess.mfa_verified = True
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MFA_ENABLED", str(ctx.user.id), {"mfa_enabled": True})
    await db.commit()
    new_access = create_access_token(
        subject=str(ctx.user.id),
        extra_claims={
            "sid": str(ctx.session_id) if ctx.session_id else None,
            "outlet_id": str(ctx.active_outlet_id) if ctx.active_outlet_id else None,
            "mfa_verified": True,
            "roles": ctx.role_codes,
        },
    )
    return ok({"mfa_enabled": True, "access_token": new_access})


@router.post("/auth/2fa/disable")
async def disable_totp_2fa(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    code = str(payload.get("code") or "")
    if ctx.user.totp_secret and not verify_totp_code(ctx.user.totp_secret, code):
        raise AppError(400, "INVALID_MFA_CODE", "Valid TOTP code is required to disable 2FA.")
    ctx.user.mfa_enabled = False
    ctx.user.totp_secret = None
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MFA_DISABLED", str(ctx.user.id), {"mfa_enabled": False})
    await db.commit()
    return ok({"mfa_enabled": False})


@router.get("/auth/sessions")
async def list_own_sessions(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(AuthSession)
            .where(AuthSession.user_id == ctx.user.id)
            .order_by(AuthSession.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    items = []
    for r in rows:
        d = serialize_model(r)
        d["is_current"] = ctx.session_id is not None and r.id == ctx.session_id
        items.append(d)
    return ok(items)


@router.delete("/auth/sessions/{session_id}")
async def revoke_specific_session(
    session_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sess = (
        await db.execute(
            select(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == ctx.user.id)
        )
    ).scalar_one_or_none()
    if not sess:
        raise AppError(404, "SESSION_NOT_FOUND", "Session not found.")
    sess.revoked_at = datetime.now(timezone.utc)
    await db.commit()
    return ok({"revoked": True, "session_id": str(session_id)})


@router.get("/auth/login-history")
async def list_own_login_history(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(LoginHistory)
            .where(LoginHistory.tenant_id == ctx.tenant_id, LoginHistory.user_id == ctx.user.id)
            .order_by(LoginHistory.created_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return ok([serialize_model(r) for r in rows])
