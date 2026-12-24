from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from typing import Any
import uuid
from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.crud_helpers import check_row_version, entity_history_response, paginate_query
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import CurrentUserContext, get_current_user, require_permission
from app.core.exceptions import AppError
from app.core.rbac import DEFAULT_RBAC_MATRIX, MODULES, PERMISSION_ACTIONS, PERMISSION_CATALOGUE, ROLE_DEFINITIONS
from app.core.security import hash_password
from app.models.bil_pay_fin import Check, FxRate, Journal, Receipt
from app.models.flr_ord_kds import Order, Station
from app.models.iam_mnu_prc import (
    AuthSession,
    Charge,
    DocumentSequence,
    Grant,
    MenuItem,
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
from app.services.storage_service import check_minio_health

router = APIRouter(tags=["M01 IAM, Settings & System"])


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
    raw_pw = str(payload.get("password") or "Staff@2026!")
    usr = User(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        login_name=lname,
        full_name=str(payload.get("full_name") or lname),
        full_name_km=str(payload.get("full_name_km") or ""),
        email=str(payload.get("email") or f"{lname}@ictbmc-cafe.com.kh"),
        password_hash=hash_password(raw_pw),
        enabled=bool(payload.get("enabled", True)),
        mfa_enabled=bool(payload.get("mfa_enabled", False)),
        discount_ceiling=Decimal(str(payload.get("discount_ceiling", "1.00"))),
        default_outlet_id=uuid.UUID(str(payload["default_outlet_id"])) if payload.get("default_outlet_id") else ctx.active_outlet_id,
    )
    db.add(usr)
    await db.flush()
    if payload.get("role_code") and (payload.get("outlet_id") or usr.default_outlet_id):
        db.add(
            Grant(
                tenant_id=ctx.tenant_id,
                created_by=ctx.user.id,
                user_id=usr.id,
                outlet_id=uuid.UUID(str(payload.get("outlet_id") or usr.default_outlet_id)),
                role_code=str(payload["role_code"]).upper(),
                active=True,
            )
        )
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
    for f in ("full_name", "full_name_km", "email", "enabled", "mfa_enabled"):
        if f in payload and payload[f] is not None:
            setattr(usr, f, payload[f])
    if "discount_ceiling" in payload and payload["discount_ceiling"] is not None:
        usr.discount_ceiling = Decimal(str(payload["discount_ceiling"]))
    if payload.get("password"):
        usr.password_hash = hash_password(str(payload["password"]))
    usr.row_version += 1
    await db.commit()
    return ok(serialize_model(usr))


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
    now = datetime.now(timezone.utc)
    usr.enabled = False
    usr.disable_reason = str(payload.get("reason") or "Account suspended by administrator")
    usr.row_version += 1

    sessions = (
        await db.execute(select(AuthSession).where(AuthSession.user_id == usr.id, AuthSession.revoked_at.is_(None)))
    ).scalars().all()
    for s in sessions:
        s.revoked_at = now
    await record_audit_event(
        db,
        ctx.tenant_id,
        ctx.user.login_name,
        "USER_SUSPENDED",
        str(usr.id),
        {"reason": usr.disable_reason, "revoked_sessions": len(sessions)},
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
    uid = uuid.UUID(str(payload["user_id"]))
    oid = uuid.UUID(str(payload["outlet_id"]))
    rc = str(payload["role_code"]).upper()
    vf = datetime.fromisoformat(str(payload["valid_from"]).replace("Z", "+00:00")) if payload.get("valid_from") else datetime.now(timezone.utc)
    vu = datetime.fromisoformat(str(payload["valid_until"]).replace("Z", "+00:00")) if payload.get("valid_until") else None
    g = Grant(
        tenant_id=ctx.tenant_id,
        created_by=ctx.user.id,
        user_id=uid,
        outlet_id=oid,
        role_code=rc,
        valid_from=vf,
        valid_until=vu,
        active=bool(payload.get("active", True)),
    )
    db.add(g)
    await db.flush()
    await record_audit_event(db, ctx.tenant_id, ctx.user.login_name, "GRANT_CREATED", str(g.id), serialize_model(g), outlet_id=oid)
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
    if "role_code" in payload and payload["role_code"]:
        g.role_code = str(payload["role_code"]).upper()
    if "valid_until" in payload:
        g.valid_until = datetime.fromisoformat(str(payload["valid_until"]).replace("Z", "+00:00")) if payload["valid_until"] else None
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
    if payload.get("valid_until"):
        g.valid_until = datetime.fromisoformat(str(payload["valid_until"]).replace("Z", "+00:00"))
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
        tenant.usd_to_khr_rate = rate
        db.add(FxRate(tenant_id=ctx.tenant_id, created_by=ctx.user.id, from_currency="USD", to_currency="KHR", rate=rate, published=True))
    if "cashier_discount_ceiling" in payload and payload["cashier_discount_ceiling"] is not None:
        tenant.cashier_discount_ceiling = Decimal(str(payload["cashier_discount_ceiling"]))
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
    modules_payload: dict[str, dict[str, bool]] = payload.get("modules") or payload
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


@router.get("/notifications")
async def list_notifications(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Notification)
            .where(
                Notification.tenant_id == ctx.tenant_id,
                (Notification.outlet_id == ctx.active_outlet_id) | (Notification.outlet_id.is_(None)),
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
            select(Notification).where(Notification.tenant_id == ctx.tenant_id, Notification.is_read.is_(False))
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
        await db.execute(select(Notification).where(Notification.id == notification_id, Notification.tenant_id == ctx.tenant_id))
    ).scalar_one_or_none()
    if n:
        n.is_read = True
        await db.commit()
    return ok({"read": True})


@router.get("/system/health")
async def system_health_dashboard(ctx: CurrentUserContext = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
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

    backup_dir = Path(settings.BACKUP_DIR)
    backup_files = []
    if backup_dir.exists():
        for f in sorted(backup_dir.glob("*.dump.gz"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]:
            st = f.stat()
            backup_files.append(
                {
                    "filename": f.name,
                    "size_bytes": st.st_size,
                    "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                }
            )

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
                "POSTGRES": {"online": True, "tables": 72},
                "MINIO": minio_status,
                "PG_BACKUP": {
                    "online": len(backup_files) > 0 or backup_dir.exists(),
                    "backup_count": len(backup_files),
                    "latest": backup_files[0] if backup_files else None,
                    "retention_days": 14,
                },
                "KHQR_ADAPTER": {"online": True, "mode": "authenticated_hmac_webhook"},
            },
            "backups": backup_files,
        }
    )


@router.get("/system/backup/export")
async def export_logical_backup(
    ctx: CurrentUserContext = Depends(require_permission("IAM", "view")),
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
    body = json.dumps(snapshot, indent=2).encode("utf-8")
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="cfms_bmc_logical_backup.json"'},
    )
