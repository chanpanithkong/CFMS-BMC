from typing import Any
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUserContext
from app.core.exceptions import AppError
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent
from app.schemas.common import ok, page_response, serialize_model


def check_row_version(obj: Any, payload: dict[str, Any]) -> None:
    """SEC-12 / NFR-11: Reject stale updates when row_version does not match."""
    if "row_version" in payload and payload["row_version"] is not None:
        expected = int(payload["row_version"])
        actual = int(getattr(obj, "row_version", 1))
        if expected != actual:
            raise AppError(
                409,
                "STALE_VERSION",
                f"Record version mismatch: expected {expected}, current is {actual}. Reload and retry (SEC-12).",
                details={"current_version": actual},
            )


def target_outlet_id(ctx: CurrentUserContext, payload: dict[str, Any] | None = None) -> uuid.UUID:
    """Outlet a new record is created for: the requested one if the caller works there, otherwise the active one."""
    raw = (payload or {}).get("outlet_id") or ctx.active_outlet_id
    if raw is None:
        raise AppError(422, "OUTLET_REQUIRED", "Select an outlet first.")
    oid = uuid.UUID(str(raw))
    if oid not in ctx.scope_outlet_ids:
        raise AppError(403, "OUTLET_FORBIDDEN", "Outlet outside active staff grants (SEC-02).")
    return oid


def apply_outlet_scope(stmt, model: Any, ctx: CurrentUserContext, outlet_id_param: str | None = None):
    if hasattr(model, "tenant_id"):
        stmt = stmt.where(model.tenant_id == ctx.tenant_id)
    if hasattr(model, "outlet_id"):
        if outlet_id_param:
            oid = uuid.UUID(str(outlet_id_param))
            if oid not in ctx.scope_outlet_ids:
                raise AppError(403, "OUTLET_FORBIDDEN", "Outlet outside active staff grants (SEC-02).")
            stmt = stmt.where((model.outlet_id == oid) | (model.outlet_id.is_(None)))
        elif ctx.active_outlet_id is not None:
            stmt = stmt.where((model.outlet_id == ctx.active_outlet_id) | (model.outlet_id.is_(None)))
        else:
            stmt = stmt.where((model.outlet_id.in_(ctx.scope_outlet_ids)) | (model.outlet_id.is_(None)))
    return stmt


async def paginate_query(
    db: AsyncSession,
    stmt,
    page: int = 1,
    page_size: int = 25,
    serializer=None,
) -> dict[str, Any]:
    p = max(1, page)
    ps = max(1, min(200, page_size))
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = int((await db.execute(count_stmt)).scalar_one() or 0)
    rows = (await db.execute(stmt.offset((p - 1) * ps).limit(ps))).scalars().all()
    fn = serializer or serialize_model
    items = [fn(r) for r in rows]
    return page_response(items, total=total, page=p, page_size=ps)


async def entity_history_response(db: AsyncSession, tenant_id: uuid.UUID, entity_id: uuid.UUID) -> dict[str, Any]:
    evs = (
        await db.execute(
            select(AuditEvent)
            .where(AuditEvent.tenant_id == tenant_id, AuditEvent.source_ref == str(entity_id))
            .order_by(AuditEvent.occurred_at.desc())
        )
    ).scalars().all()
    return ok([serialize_model(e) for e in evs])
