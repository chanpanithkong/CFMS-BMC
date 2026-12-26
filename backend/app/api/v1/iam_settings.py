from datetime import datetime, time, timezone
from decimal import Decimal
import json
from typing import Any
import uuid
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import check_password_strength, revoke_sessions
from app.api.v1.crud_helpers import check_row_version, entity_history_response, paginate_query
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.deps import CurrentUserContext, get_current_user, require_permission
from app.core.exceptions import AppError
from app.core.rbac import DEFAULT_RBAC_MATRIX, MODULES, PERMISSION_ACTIONS, PERMISSION_CATALOGUE, ROLE_DEFINITIONS
from app.core.security import hash_password, temporary_password
from app.models.bil_pay_fin import Check, FxRate, Journal, Receipt
from app.models.flr_ord_kds import Order, Station
from app.models.iam_mnu_prc import (
    AuthSession,
    Charge,
    DocumentSequence,
    Grant,
    MenuItem,
    MessageChannel,
    MessageDelivery,
    Notification,
    Outlet,
    RolePermission,
    Tenant,
    Terminal,
    User,
)
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent, Customer, Ingredient, Lot
from app.schemas.common import ok, serialize_model
from app.services.common import record_audit_event
from app.services import messaging
from app.services.backups import backup_status, saved_backups
from app.services.storage_service import check_minio_health

router = APIRouter(tags=["M01 IAM, Settings & System"])

ROLE_CODES = {r["code"] for r in ROLE_DEFINITIONS}


def _check_outlet_settings(zone: str, cutoff: str, currency: str, *policies: str) -> None:
    try:
        ZoneInfo(zone)
        time.fromisoformat(cutoff)
    except (ValueError, OSError, KeyError) as exc:
        raise AppError(422, "INVALID_OUTLET_SETTINGS", "Enter a valid time zone and a cutoff time such as 04:00.") from exc
    if currency not in {"USD", "KHR"}:
        raise AppError(422, "INVALID_OUTLET_SETTINGS", "The currency is USD or KHR.")
    if any(p not in {"prepay", "postpay"} for p in policies):
        raise AppError(422, "INVALID_OUTLET_SETTINGS", "The payment policy is prepay or postpay.")


def _parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


async def _new_grant(db: AsyncSession, ctx: CurrentUserContext, user_id: Any, outlet_id: Any, role_code: Any, valid_from: Any = None, valid_until: Any = None) -> Grant:
    """FR-007 / FR-008: a known role for a known person at a known outlet, for a period that makes sense."""
    uid, oid, role = uuid.UUID(str(user_id)), uuid.UUID(str(outlet_id)), str(role_code).upper()
    if role not in ROLE_CODES:
        raise AppError(422, "INVALID_ROLE", f"Unknown role '{role}'.")
    if (await db.execute(select(User.id).where(User.id == uid))).first() is None:
        raise AppError(404, "USER_NOT_FOUND", "User not found.")
    if (await db.execute(select(Outlet.id).where(Outlet.id == oid))).first() is None:
        raise AppError(404, "OUTLET_NOT_FOUND", "Outlet not found.")
    start, end = _parse_time(valid_from) or datetime.now(timezone.utc), _parse_time(valid_until)
    if valid_from and end is not None and end <= start:
        raise AppError(422, "INVALID_PERIOD", "The role must end after it starts.")
    grant = Grant(tenant_id=ctx.tenant_id, created_by=ctx.user.id, user_id=uid, outlet_id=oid, role_code=role, valid_from=start, valid_until=end, active=True)
    db.add(grant)
    await db.flush()
    return grant


def _protect_own_admin_role(ctx: CurrentUserContext, grant: Grant) -> None:
    if grant.user_id == ctx.user.id and grant.role_code == "ADM":
        raise AppError(409, "OWN_ADMIN_ROLE", "Another administrator must change your own administrator role.")


# ─── Outlets (API-IAM-001..006) ────────────────────────────────────────────

@router.get("/outlets")
async def list_outlets(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Outlet).where(Outlet.tenant_id == ctx.tenant_id).order_by(Outlet.code.asc())
    if q:
        stmt = stmt.where((Outlet.code.ilike(f"%{q}%")) | (Outlet.name.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/outlets", status_code=201)
async def create_outlet(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:C")),
    db: AsyncSession = Depends(get_db),
):
    code = str(payload.get("code") or "").strip().upper()
    if not code or not payload.get("name"):
        raise AppError(422, "VALIDATION_ERROR", "code and name are required.")
    dup = (
        await db.execute(select(Outlet).where(Outlet.tenant_id == ctx.tenant_id, Outlet.code == code))
    ).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_OUTLET", f"Outlet '{code}' already exists.")
    outlet = Outlet(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        updated_by=ctx.user.id,
        code=code,
        name=str(payload["name"]),
        name_km=str(payload.get("name_km") or payload["name"]),
        zone=str(payload.get("zone") or "Asia/Phnom_Penh"),
        trading_cutoff=str(payload.get("trading_cutoff") or "04:00"),
        base_currency=str(payload.get("base_currency") or "USD"),
        address=str(payload.get("address") or ""),
        phone=str(payload.get("phone") or ""),
        active=bool(payload.get("active", True)),
        counter_service_policy=str(payload.get("counter_service_policy") or "prepay"),
        table_service_policy=str(payload.get("table_service_policy") or "postpay"),
    )
    _check_outlet_settings(outlet.zone, outlet.trading_cutoff, outlet.base_currency, outlet.counter_service_policy, outlet.table_service_policy)
    db.add(outlet)
    await db.flush()
    # Auto-grant creator ADM & LEAD on the newly created outlet
    for rc in ("ADM", "LEAD"):
        db.add(Grant(tenant_id=ctx.tenant_id, user_id=ctx.user.id, outlet_id=outlet.id, role_code=rc, active=True))
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "OUTLET_CREATED", str(outlet.id), serialize_model(outlet), outlet_id=outlet.id)
    await db.commit()
    return ok(serialize_model(outlet))


@router.get("/outlets/{outlet_id}")
async def get_outlet(
    outlet_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:V")),
    db: AsyncSession = Depends(get_db),
):
    outlet = (
        await db.execute(select(Outlet).where(Outlet.id == outlet_id, Outlet.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not outlet:
        raise AppError(404, "NOT_FOUND", "Outlet not found.")
    return ok(serialize_model(outlet))


@router.patch("/outlets/{outlet_id}")
async def update_outlet(
    outlet_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:U")),
    db: AsyncSession = Depends(get_db),
):
    """FR-002 / AC-002: Updating outlet display name preserves immutable receipt & report_run snapshots."""
    outlet = (
        await db.execute(select(Outlet).where(Outlet.id == outlet_id, Outlet.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not outlet:
        raise AppError(404, "NOT_FOUND", "Outlet not found.")
    check_row_version(outlet, payload)
    before = serialize_model(outlet)
    for f in ("name", "name_km", "zone", "trading_cutoff", "base_currency", "address", "phone", "counter_service_policy", "table_service_policy", "active"):
        if f in payload and payload[f] is not None:
            setattr(outlet, f, payload[f])
    _check_outlet_settings(outlet.zone, outlet.trading_cutoff, outlet.base_currency, outlet.counter_service_policy, outlet.table_service_policy)
    outlet.row_version += 1
    outlet.updated_by = ctx.user.id
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "OUTLET_UPDATED", str(outlet.id), {"before": before, "after": serialize_model(outlet)}, outlet_id=outlet.id)
    await db.commit()
    return ok(serialize_model(outlet))


@router.post("/outlets/{outlet_id}/activate")
async def activate_outlet(
    outlet_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:M")),
    db: AsyncSession = Depends(get_db),
):
    outlet = (
        await db.execute(select(Outlet).where(Outlet.id == outlet_id, Outlet.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not outlet:
        raise AppError(404, "NOT_FOUND", "Outlet not found.")
    if payload.get("trading_cutoff"):
        outlet.trading_cutoff = str(payload["trading_cutoff"])
    if payload.get("zone"):
        outlet.zone = str(payload["zone"])
    _check_outlet_settings(outlet.zone, outlet.trading_cutoff, outlet.base_currency)
    outlet.active = True
    outlet.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "OUTLET_ACTIVATED", str(outlet.id), serialize_model(outlet), outlet_id=outlet.id)
    await db.commit()
    return ok(serialize_model(outlet))


@router.get("/outlets/{outlet_id}/history")
async def outlet_history(
    outlet_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.outlets:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, outlet_id)


# ─── Terminals (API-IAM-007..013) ──────────────────────────────────────────

@router.get("/terminals")
async def list_terminals(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    outlet_id: uuid.UUID | None = None,
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Terminal).where(Terminal.tenant_id == ctx.tenant_id).order_by(Terminal.terminal_code.asc())
    if outlet_id:
        stmt = stmt.where(Terminal.outlet_id == outlet_id)
    if q:
        stmt = stmt.where((Terminal.terminal_code.ilike(f"%{q}%")) | (Terminal.name.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/terminals", status_code=201)
async def create_terminal(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:C")),
    db: AsyncSession = Depends(get_db),
):
    oid = uuid.UUID(str(payload.get("outlet_id") or ctx.active_outlet_id))
    if (await db.execute(select(Outlet.id).where(Outlet.id == oid, Outlet.active.is_(True)))).first() is None:
        raise AppError(409, "INVALID_OUTLET", "Target outlet is missing or inactive.")
    tcode = str(payload.get("terminal_code") or "").strip().upper()
    if not tcode:
        raise AppError(422, "VALIDATION_ERROR", "terminal_code is required.")
    dup = (
        await db.execute(select(Terminal).where(Terminal.tenant_id == ctx.tenant_id, Terminal.terminal_code == tcode))
    ).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_TERMINAL", f"Terminal '{tcode}' already exists.")
    term = Terminal(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        outlet_id=oid,
        terminal_code=tcode,
        name=str(payload.get("name") or tcode),
        printer_profile=str(payload.get("printer_profile") or "ESC_POS_80MM"),
        enabled=bool(payload.get("enabled", True)),
        paired_at=datetime.now(timezone.utc),
    )
    db.add(term)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TERMINAL_CREATED", str(term.id), serialize_model(term), outlet_id=oid)
    await db.commit()
    return ok(serialize_model(term))


@router.get("/terminals/{terminal_id}")
async def get_terminal(
    terminal_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:V")),
    db: AsyncSession = Depends(get_db),
):
    term = (
        await db.execute(select(Terminal).where(Terminal.id == terminal_id, Terminal.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not term:
        raise AppError(404, "NOT_FOUND", "Terminal not found.")
    return ok(serialize_model(term))


@router.patch("/terminals/{terminal_id}")
async def update_terminal(
    terminal_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:U")),
    db: AsyncSession = Depends(get_db),
):
    term = (
        await db.execute(select(Terminal).where(Terminal.id == terminal_id, Terminal.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not term:
        raise AppError(404, "NOT_FOUND", "Terminal not found.")
    check_row_version(term, payload)
    for f in ("name", "printer_profile", "enabled"):
        if f in payload and payload[f] is not None:
            setattr(term, f, payload[f])
    term.row_version += 1
    await db.commit()
    return ok(serialize_model(term))


@router.post("/terminals/{terminal_id}/pair")
async def pair_terminal(
    terminal_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-003 / BR-IAM-02: Pair register to one approved outlet."""
    term = (
        await db.execute(select(Terminal).where(Terminal.id == terminal_id, Terminal.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not term:
        raise AppError(404, "NOT_FOUND", "Terminal not found.")
    if payload.get("outlet_id"):
        oid = uuid.UUID(str(payload["outlet_id"]))
        outlet = (await db.execute(select(Outlet).where(Outlet.id == oid, Outlet.tenant_id == ctx.tenant_id))).scalar_one_or_none()
        if not outlet or not outlet.active:
            raise AppError(409, "INVALID_OUTLET", "Target outlet is missing or inactive.")
        term.outlet_id = oid
    term.enabled = True
    term.paired_at = datetime.now(timezone.utc)
    term.revoked_at = None
    term.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TERMINAL_PAIRED", str(term.id), serialize_model(term), outlet_id=term.outlet_id)
    await db.commit()
    return ok(serialize_model(term))


@router.post("/terminals/{terminal_id}/revoke")
async def revoke_terminal(
    terminal_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-004 / SEC-11: Invalidate retired terminal's active access."""
    term = (
        await db.execute(select(Terminal).where(Terminal.id == terminal_id, Terminal.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if not term:
        raise AppError(404, "NOT_FOUND", "Terminal not found.")
    now = datetime.now(timezone.utc)
    term.enabled = False
    term.revoked_at = now
    term.revoke_reason = str(payload.get("reason") or "Terminal retired")
    term.row_version += 1
    # Revoke active sessions bound to this terminal
    sessions = (
        await db.execute(select(AuthSession).where(AuthSession.terminal_id == term.id, AuthSession.revoked_at.is_(None)))
    ).scalars().all()
    for s in sessions:
        s.revoked_at = now
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TERMINAL_REVOKED", str(term.id), {"reason": term.revoke_reason}, outlet_id=term.outlet_id)
    await db.commit()
    return ok(serialize_model(term))


@router.get("/terminals/{terminal_id}/history")
async def terminal_history(
    terminal_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.terminals:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, terminal_id)


# ─── Users (API-IAM-014..019) ──────────────────────────────────────────────

@router.get("/users")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    q: str | None = None,
    ctx: CurrentUserContext = Depends(require_permission("iam.users:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).where(User.tenant_id == ctx.tenant_id).order_by(User.login_name.asc())
    if q:
        stmt = stmt.where((User.login_name.ilike(f"%{q}%")) | (User.full_name.ilike(f"%{q}%")))
    return await paginate_query(db, stmt, page, page_size)


@router.post("/users", status_code=201)
async def create_user(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.users:C")),
    db: AsyncSession = Depends(get_db),
):
    lname = str(payload.get("login_name") or "").strip()
    if not lname:
        raise AppError(422, "VALIDATION_ERROR", "login_name is required.")
    dup = (
        await db.execute(select(User).where(User.tenant_id == ctx.tenant_id, User.login_name == lname))
    ).scalar_one_or_none()
    if dup:
        raise AppError(409, "DUPLICATE_USER", f"User '{lname}' already exists.")
    raw_pw = str(payload.get("password") or "")
    check_password_strength(raw_pw)
    usr = User(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        login_name=lname,
        full_name=str(payload.get("full_name") or lname),
        full_name_km=str(payload.get("full_name_km") or ""),
        email=str(payload.get("email") or f"{lname}@ictbmc-cafe.com.kh"),
        password_hash=hash_password(raw_pw),
        must_change_password=True,
        enabled=bool(payload.get("enabled", True)),
        # Staff turn this on themselves, by pairing their own authenticator.
        mfa_enabled=False,
        discount_ceiling=Decimal(str(payload.get("discount_ceiling", "1.00"))),
        default_outlet_id=uuid.UUID(str(payload["default_outlet_id"])) if payload.get("default_outlet_id") else ctx.active_outlet_id,
    )
    db.add(usr)
    await db.flush()
    if payload.get("role_code") and (payload.get("outlet_id") or usr.default_outlet_id):
        await _new_grant(db, ctx, usr.id, payload.get("outlet_id") or usr.default_outlet_id, payload["role_code"])
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "USER_CREATED", str(usr.id), serialize_model(usr))
    await db.commit()
    return ok(serialize_model(usr))


@router.get("/users/{user_id}")
async def get_user(
    user_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.users:V")),
    db: AsyncSession = Depends(get_db),
):
    usr = (await db.execute(select(User).where(User.id == user_id, User.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not usr:
        raise AppError(404, "NOT_FOUND", "User not found.")
    grants = (await db.execute(select(Grant).where(Grant.user_id == usr.id))).scalars().all()
    data = serialize_model(usr)
    data["grants"] = [serialize_model(g) for g in grants]
    return ok(data)


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.users:U")),
    db: AsyncSession = Depends(get_db),
):
    usr = (await db.execute(select(User).where(User.id == user_id, User.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not usr:
        raise AppError(404, "NOT_FOUND", "User not found.")
    check_row_version(usr, payload)
    for f in ("full_name", "full_name_km", "email"):
        if f in payload and payload[f] is not None:
            setattr(usr, f, payload[f])
    if payload.get("enabled") is False and usr.enabled:
        _refuse_own_account(ctx, usr)
        usr.enabled = False
        await revoke_sessions(db, usr.id)
    elif payload.get("enabled") is True and not usr.enabled:
        usr.enabled, usr.disable_reason, usr.failed_attempts, usr.locked_until = True, None, 0, None
    if payload.get("mfa_enabled") is True and not usr.mfa_enabled:
        raise AppError(422, "MFA_NEEDS_PAIRING", "Staff turn on two-factor sign-in themselves, on their account page.")
    if payload.get("mfa_enabled") is False and usr.mfa_enabled:
        # A lost phone: the person signs in again and pairs a new one.
        _refuse_own_account(ctx, usr)
        usr.mfa_enabled, usr.totp_secret = False, None
        await revoke_sessions(db, usr.id)
        await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MFA_RESET", str(usr.id), {"login_name": usr.login_name})
    if "discount_ceiling" in payload and payload["discount_ceiling"] is not None:
        usr.discount_ceiling = Decimal(str(payload["discount_ceiling"]))
    if payload.get("password"):
        check_password_strength(str(payload["password"]))
        usr.password_hash = hash_password(str(payload["password"]))
        usr.must_change_password = usr.id != ctx.user.id
        await revoke_sessions(db, usr.id, keep=ctx.session_id)
        await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "PASSWORD_RESET", str(usr.id), {"login_name": usr.login_name})
    usr.row_version += 1
    await db.commit()
    return ok(serialize_model(usr))


@router.post("/users/{user_id}/reset-password")
async def reset_user_password(
    user_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.users:U")),
    db: AsyncSession = Depends(get_db),
):
    """Gives a random temporary password, shown once. The person must choose their own at the next sign-in."""
    usr = (await db.execute(select(User).where(User.id == user_id, User.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not usr:
        raise AppError(404, "NOT_FOUND", "User not found.")
    _refuse_own_account(ctx, usr)
    temporary = temporary_password()
    usr.password_hash, usr.must_change_password = hash_password(temporary), True
    usr.failed_attempts, usr.locked_until = 0, None
    usr.row_version += 1
    await revoke_sessions(db, usr.id)
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "PASSWORD_RESET", str(usr.id), {"login_name": usr.login_name})
    await db.commit()
    return ok({"login_name": usr.login_name, "temporary_password": temporary})


def _refuse_own_account(ctx: CurrentUserContext, usr: User) -> None:
    if usr.id == ctx.user.id:
        raise AppError(409, "OWN_ACCOUNT", "Another administrator must do this for your own account.")


@router.post("/users/{user_id}/disable")
async def disable_user(
    user_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.users:M")),
    db: AsyncSession = Depends(get_db),
):
    """FR-005 / AC-005 / SEC-11: Disable active staff sessions immediately after account suspension."""
    usr = (await db.execute(select(User).where(User.id == user_id, User.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not usr:
        raise AppError(404, "NOT_FOUND", "User not found.")
    _refuse_own_account(ctx, usr)
    usr.enabled = False
    usr.disable_reason = str(payload.get("reason") or "Account suspended by administrator")
    usr.row_version += 1

    ended = await revoke_sessions(db, usr.id)
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "USER_SUSPENDED",
        str(usr.id),
        {"reason": usr.disable_reason, "revoked_sessions": ended},
    )
    await db.commit()
    return ok(serialize_model(usr))


@router.get("/users/{user_id}/history")
async def user_history(
    user_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.users:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, user_id)


# ─── Grants (API-IAM-020..026) ─────────────────────────────────────────────

@router.get("/grants")
async def list_grants(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    user_id: uuid.UUID | None = None,
    outlet_id: uuid.UUID | None = None,
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:V")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Grant).where(Grant.tenant_id == ctx.tenant_id).order_by(Grant.created_at.desc())
    if user_id:
        stmt = stmt.where(Grant.user_id == user_id)
    if outlet_id:
        stmt = stmt.where(Grant.outlet_id == outlet_id)
    return await paginate_query(db, stmt, page, page_size)


@router.post("/grants", status_code=201)
async def create_grant(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:C")),
    db: AsyncSession = Depends(get_db),
):
    g = await _new_grant(
        db, ctx, payload["user_id"], payload["outlet_id"], payload["role_code"], payload.get("valid_from"), payload.get("valid_until")
    )
    if payload.get("active") is False:
        g.active = False
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "GRANT_CREATED", str(g.id), serialize_model(g), outlet_id=g.outlet_id)
    await db.commit()
    return ok(serialize_model(g))


@router.get("/grants/{grant_id}")
async def get_grant(
    grant_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:V")),
    db: AsyncSession = Depends(get_db),
):
    g = (await db.execute(select(Grant).where(Grant.id == grant_id, Grant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not g:
        raise AppError(404, "NOT_FOUND", "Grant not found.")
    return ok(serialize_model(g))


@router.patch("/grants/{grant_id}")
async def update_grant(
    grant_id: uuid.UUID,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:U")),
    db: AsyncSession = Depends(get_db),
):
    g = (await db.execute(select(Grant).where(Grant.id == grant_id, Grant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not g:
        raise AppError(404, "NOT_FOUND", "Grant not found.")
    check_row_version(g, payload)
    _protect_own_admin_role(ctx, g)
    if "role_code" in payload and payload["role_code"]:
        g.role_code = str(payload["role_code"]).upper()
        if g.role_code not in ROLE_CODES:
            raise AppError(422, "INVALID_ROLE", f"Unknown role '{g.role_code}'.")
    if "valid_until" in payload:
        g.valid_until = _parse_time(payload["valid_until"])
        if g.valid_until and g.valid_until <= (g.valid_from if g.valid_from.tzinfo else g.valid_from.replace(tzinfo=timezone.utc)):
            raise AppError(422, "INVALID_PERIOD", "The role must end after it starts.")
    if "active" in payload and payload["active"] is not None:
        g.active = bool(payload["active"])
    g.row_version += 1
    await db.commit()
    return ok(serialize_model(g))


@router.post("/grants/{grant_id}/assign")
async def assign_grant(
    grant_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:M")),
    db: AsyncSession = Depends(get_db),
):
    g = (await db.execute(select(Grant).where(Grant.id == grant_id, Grant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not g:
        raise AppError(404, "NOT_FOUND", "Grant not found.")
    if not g.active or "valid_until" in payload:
        # A new period replaces the one that ended when the role was revoked.
        g.valid_until = _parse_time(payload.get("valid_until"))
        if g.valid_until and g.valid_until <= datetime.now(timezone.utc):
            raise AppError(422, "INVALID_PERIOD", "The role must end in the future.")
    g.active = True
    g.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "GRANT_ASSIGNED", str(g.id), serialize_model(g), outlet_id=g.outlet_id)
    await db.commit()
    return ok(serialize_model(g))


@router.post("/grants/{grant_id}/revoke")
async def revoke_grant(
    grant_id: uuid.UUID,
    payload: dict[str, Any] = Body(default={}),
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:M")),
    db: AsyncSession = Depends(get_db),
):
    g = (await db.execute(select(Grant).where(Grant.id == grant_id, Grant.tenant_id == ctx.tenant_id))).scalar_one_or_none()
    if not g:
        raise AppError(404, "NOT_FOUND", "Grant not found.")
    _protect_own_admin_role(ctx, g)
    g.active = False
    g.revoke_reason = str(payload.get("reason") or "Grant revoked")
    g.valid_until = datetime.now(timezone.utc)
    g.row_version += 1
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "GRANT_REVOKED", str(g.id), {"reason": g.revoke_reason}, outlet_id=g.outlet_id)
    await db.commit()
    return ok(serialize_model(g))


@router.get("/grants/{grant_id}/history")
async def grant_history(
    grant_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(require_permission("iam.grants:V")),
    db: AsyncSession = Depends(get_db),
):
    return await entity_history_response(db, ctx.tenant_id, grant_id)


# ─── Settings, RBAC Matrix, Notifications & System Health ──────────────────

@router.get("/settings/profile")
async def get_tenant_profile(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    tenant = (await db.execute(select(Tenant).where(Tenant.id == ctx.tenant_id))).scalar_one()
    return ok(serialize_model(tenant))


@router.patch("/settings/profile")
async def update_tenant_profile(
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("IAM", "update")),
    db: AsyncSession = Depends(get_db),
):
    tenant = (await db.execute(select(Tenant).where(Tenant.id == ctx.tenant_id))).scalar_one()
    if payload.get("require_admin_2fa") and not ctx.mfa_verified:
        raise AppError(409, "MFA_SETUP_FIRST", "Set up two-factor sign-in for yourself first; otherwise you lock yourself out.")
    for f in (
        "name",
        "name_km",
        "tax_id",
        "phone",
        "email",
        "address",
        "default_zone",
        "trading_cutoff",
        "base_currency",
        "secondary_currency",
        "idle_lock_minutes",
        "receipt_footer_en",
        "receipt_footer_km",
        "require_admin_2fa",
    ):
        if f in payload and payload[f] is not None:
            setattr(tenant, f, payload[f])
    if "usd_to_khr_rate" in payload and payload["usd_to_khr_rate"] is not None:
        rate = Decimal(str(payload["usd_to_khr_rate"]))
        if rate <= 0:
            raise AppError(422, "INVALID_RATE", "The exchange rate must be more than zero.")
        if rate != Decimal(str(tenant.usd_to_khr_rate)):
            if not ctx.can("PAY", "approve"):
                raise AppError(403, "PERMISSION_DENIED", "Finance publishes a new exchange rate (Payments, Exchange rates).")
            tenant.usd_to_khr_rate = rate
            db.add(FxRate(tenant_id=ctx.tenant_id, created_by=ctx.user.id, from_currency="USD", to_currency="KHR", rate=rate, published=True))
    if "cashier_discount_ceiling" in payload and payload["cashier_discount_ceiling"] is not None:
        tenant.cashier_discount_ceiling = Decimal(str(payload["cashier_discount_ceiling"]))
        if tenant.cashier_discount_ceiling < 0:
            raise AppError(422, "INVALID_AMOUNT", "The discount ceiling cannot be negative.")
    _check_outlet_settings(tenant.default_zone, tenant.trading_cutoff, tenant.base_currency)
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "TENANT_PROFILE_UPDATED", str(tenant.id), serialize_model(tenant))
    await db.commit()
    return ok(serialize_model(tenant))


@router.get("/settings/rbac")
async def get_rbac_matrix(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(RolePermission).where(RolePermission.tenant_id == ctx.tenant_id))).scalars().all()
    override_map = {(r.role_code, r.module_code): r for r in rows}

    matrix: dict[str, dict[str, dict[str, bool]]] = {}
    for role in ROLE_DEFINITIONS:
        rc = role["code"]
        matrix[rc] = {}
        for mod in MODULES:
            mc = mod["code"]
            ov = override_map.get((rc, mc))
            if ov:
                matrix[rc][mc] = {a: bool(getattr(ov, f"can_{a}", False)) for a in PERMISSION_ACTIONS}
            else:
                matrix[rc][mc] = dict(DEFAULT_RBAC_MATRIX.get(rc, {}).get(mc, {a: False for a in PERMISSION_ACTIONS}))

    # Count staff grants per role
    grant_counts_rows = (
        await db.execute(
            select(Grant.role_code, func.count(func.distinct(Grant.user_id)))
            .where(Grant.tenant_id == ctx.tenant_id, Grant.active.is_(True))
            .group_by(Grant.role_code)
        )
    ).all()
    role_user_counts = {rc: int(cnt) for rc, cnt in grant_counts_rows}

    return ok(
        {
            "roles": [
                {**r, "assigned_users": role_user_counts.get(r["code"], 0)}
                for r in ROLE_DEFINITIONS
            ],
            "modules": MODULES,
            "actions": PERMISSION_ACTIONS,
            "matrix": matrix,
            "permission_catalogue_count": len(PERMISSION_CATALOGUE),
        }
    )


@router.put("/settings/rbac/{role_code}")
async def update_role_permissions(
    role_code: str,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("IAM", "update", require_2fa=True)),
    db: AsyncSession = Depends(get_db),
):
    rc = role_code.upper()
    if rc not in ROLE_CODES:
        raise AppError(422, "INVALID_ROLE", f"Unknown role '{rc}'.")
    modules_payload: dict[str, dict[str, bool]] = payload.get("modules") or payload
    if rc == "ADM" and not all((modules_payload.get("IAM") or {"view": True, "update": True}).get(a, True) for a in ("view", "update")):
        raise AppError(409, "ADMIN_ACCESS_REQUIRED", "Administrators must keep access to this page.")
    existing = (
        await db.execute(
            select(RolePermission).where(RolePermission.tenant_id == ctx.tenant_id, RolePermission.role_code == rc)
        )
    ).scalars().all()
    by_mod = {e.module_code: e for e in existing}

    for mod in MODULES:
        mc = mod["code"]
        if mc not in modules_payload:
            continue
        flags = modules_payload[mc]
        row = by_mod.get(mc)
        if row is None:
            row = RolePermission(tenant_id=ctx.tenant_id, created_by=ctx.user.id, role_code=rc, module_code=mc)
            db.add(row)
        for act in PERMISSION_ACTIONS:
            if act in flags:
                setattr(row, f"can_{act}", bool(flags[act]))
        row.row_version += 1

    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "RBAC_MATRIX_UPDATED", rc, {"role_code": rc, "modules": modules_payload})
    await db.commit()
    return await get_rbac_matrix(ctx, db)


def _my_notifications(ctx: CurrentUserContext) -> tuple[Any, ...]:
    return (
        (Notification.outlet_id == ctx.active_outlet_id) | (Notification.outlet_id.is_(None)),
        (Notification.user_id == ctx.user.id) | (Notification.user_id.is_(None)),
    )


@router.get("/notifications")
async def list_notifications(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Notification)
            .where(
                Notification.tenant_id == ctx.tenant_id,
                *_my_notifications(ctx),
            )
            .order_by(Notification.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    unread = sum(1 for r in rows if not r.is_read)
    return ok({"items": [serialize_model(r) for r in rows], "unread_count": unread})


@router.post("/notifications/read-all")
async def mark_all_notifications_read(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Notification).where(*_my_notifications(ctx), Notification.is_read.is_(False))
        )
    ).scalars().all()
    for r in rows:
        r.is_read = True
    await db.commit()
    return ok({"marked_read": len(rows)})


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    ctx: CurrentUserContext = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    n = (
        await db.execute(select(Notification).where(Notification.id == notification_id, *_my_notifications(ctx)))
    ).scalar_one_or_none()
    if n:
        n.is_read = True
        await db.commit()
    return ok({"read": True})


# ─── Message channels: Telegram, webhook, SMS, email (INT-05) ──────────────

async def _message_channel(db: AsyncSession, ctx: CurrentUserContext, kind: str) -> MessageChannel | None:
    if kind not in messaging.KINDS:
        raise AppError(404, "NOT_FOUND", "Unknown message channel.")
    return (
        await db.execute(select(MessageChannel).where(MessageChannel.tenant_id == ctx.tenant_id, MessageChannel.kind == kind).with_for_update())
    ).scalar_one_or_none()


@router.get("/settings/message-channels")
async def list_message_channels(ctx: CurrentUserContext = Depends(require_permission("IAM", "update")), db: AsyncSession = Depends(get_db)):
    saved = {c.kind: c for c in (await db.execute(select(MessageChannel).where(MessageChannel.tenant_id == ctx.tenant_id))).scalars()}
    return ok(
        {
            "sending_allowed": settings.MESSAGING_ENABLED,
            "categories": list(messaging.CATEGORIES),
            "channels": [messaging.describe(kind, saved.get(kind)) for kind in messaging.KINDS],
        }
    )


@router.put("/settings/message-channels/{kind}")
async def save_message_channel(
    kind: str,
    payload: dict[str, Any] = Body(...),
    ctx: CurrentUserContext = Depends(require_permission("IAM", "update")),
    db: AsyncSession = Depends(get_db),
):
    channel = await _message_channel(db, ctx, kind)
    before = messaging.describe(kind, channel)
    if channel is None:
        channel = MessageChannel(tenant_id=ctx.tenant_id, created_by=ctx.user.id, kind=kind, enabled=False, config={}, categories=[])
        db.add(channel)
    messaging.apply_settings(channel, payload, datetime.now(timezone.utc))
    channel.updated_by = ctx.user.id
    after = messaging.describe(kind, channel)
    await record_audit_event(
        db, ctx.tenant_id, ctx.user.login_name, "MESSAGE_CHANNEL_UPDATED", kind, {"before": before, "after": after, "key_replaced": bool(payload.get("secret"))}
    )
    await db.commit()
    return ok(after)


@router.post("/settings/message-channels/{kind}/test")
async def test_message_channel(kind: str, ctx: CurrentUserContext = Depends(require_permission("IAM", "update")), db: AsyncSession = Depends(get_db)):
    """Sends a short message with the saved settings to every recipient and reports each outcome."""
    channel = await _message_channel(db, ctx, kind)
    if channel is None:
        raise AppError(409, "CHANNEL_NOT_SET_UP", "Save the settings of this channel first.")
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "MESSAGE_CHANNEL_TESTED", kind, {"recipients": len(messaging.recipients(channel))})
    results = await messaging.send_test(db, channel, ctx.user.id)
    return ok([{"recipient": m.recipient, "status": m.status, "error": m.error} for m in results])


@router.get("/settings/message-deliveries")
async def list_message_deliveries(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    ctx: CurrentUserContext = Depends(require_permission("IAM", "update")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(MessageDelivery).where(MessageDelivery.tenant_id == ctx.tenant_id).order_by(MessageDelivery.created_at.desc())
    return await paginate_query(db, stmt, page, page_size)


@router.get("/system/health")
async def system_health_dashboard(ctx: CurrentUserContext = Depends(require_permission("IAM", "view")), db: AsyncSession = Depends(get_db)):
    counts = {}
    for label, model in [
        ("outlets", Outlet),
        ("terminals", Terminal),
        ("users", User),
        ("menu_items", MenuItem),
        ("stations", Station),
        ("orders", Order),
        ("checks", Check),
        ("receipts", Receipt),
        ("ingredients", Ingredient),
        ("lots", Lot),
        ("customers", Customer),
        ("journals", Journal),
        ("audit_events", AuditEvent),
    ]:
        cnt = (await db.execute(select(func.count()).select_from(model).where(model.tenant_id == ctx.tenant_id))).scalar_one()
        counts[label] = int(cnt or 0)

    seqs = (await db.execute(select(DocumentSequence).where(DocumentSequence.tenant_id == ctx.tenant_id))).scalars().all()
    minio_status = check_minio_health()

    backup_files = saved_backups()

    return ok(
        {
            "status": "healthy",
            "version": settings.VERSION,
            "srs_baseline": "ICTBMC-FBPOS-SRS-2026-001",
            "row_counts": counts,
            "sequences": [
                {"outlet_code": s.outlet_code, "doc_type": s.doc_type, "period_key": s.period_key, "current_value": s.current_value}
                for s in seqs
            ],
            "integrations": {
                "POSTGRES": {"online": True, "tables": len(Base.metadata.tables)},
                "MINIO": minio_status,
                "PG_BACKUP": backup_status(),
                "KHQR_ADAPTER": {
                    "online": bool(settings.PAYMENT_WEBHOOK_SECRET),
                    "mode": "simulation" if settings.PAYMENT_TEST_MODE else ("signed_webhook" if settings.PAYMENT_WEBHOOK_SECRET else "not_connected"),
                },
            },
            "backups": backup_files,
        }
    )


@router.get("/system/backup/export")
async def export_logical_backup(
    ctx: CurrentUserContext = Depends(require_permission("IAM", "export", require_2fa=True)),
    db: AsyncSession = Depends(get_db),
):
    outlets = (await db.execute(select(Outlet).where(Outlet.tenant_id == ctx.tenant_id))).scalars().all()
    items = (await db.execute(select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id))).scalars().all()
    charges = (await db.execute(select(Charge).where(Charge.tenant_id == ctx.tenant_id))).scalars().all()
    ings = (await db.execute(select(Ingredient).where(Ingredient.tenant_id == ctx.tenant_id))).scalars().all()
    snapshot = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "srs_id": "ICTBMC-FBPOS-SRS-2026-001",
        "tenant_id": str(ctx.tenant_id),
        "outlets": [serialize_model(o) for o in outlets],
        "menu_items": [serialize_model(m) for m in items],
        "charges": [serialize_model(c) for c in charges],
        "ingredients": [serialize_model(i) for i in ings],
    }
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "DATA_EXPORTED", "logical_backup", {"menu_items": len(items), "ingredients": len(ings)})
    await db.commit()
    body = json.dumps(snapshot, indent=2).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="cfms_bmc_logical_backup.json"'},
    )
