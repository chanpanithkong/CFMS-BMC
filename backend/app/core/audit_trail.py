"""
FR-131 / NFR-36: every change to controlled records leaves an audit event, whichever endpoint made it.

`get_current_user` names the actor on the session. On flush, each created, changed or deleted record of the types below
is written to audit_events with its before and after values. Business actions (approve, void, refund ...) keep their own,
more descriptive events. Secrets and guest contact details are never copied (FR-132 / SEC-28).
"""
from datetime import datetime, timezone
from typing import Any
import uuid
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

ACTOR_KEY = "audit_actor"

AUDITED = {
    "Tenant", "Outlet", "Terminal", "User", "Grant", "RolePermission", "Station", "Area", "DiningTable", "TableSession",
    "SeatAllocation", "MenuItem", "Variant", "ModifierGroup", "Option", "PriceBook", "Offer", "Charge", "Override", "FxRate",
    "Recipe", "Component", "PrepBatch", "Ingredient", "Location", "Lot", "Supplier", "PurchaseOrder", "GoodsReceipt",
    "Transfer", "Waste", "Count", "CountLine", "Adjustment", "Customer", "LoyaltyRule", "PointEvent", "Consent",
    "ChannelOrder", "PickupQueue", "Dispatch", "PartnerSettlement", "ImportBatch", "DeviceJob", "Shift", "CashEntry",
    "Closing", "Tender", "Refund", "PaymentEvent", "Split", "Remake", "Handoff", "Attachment", "LineOption",
}
SKIPPED_FIELDS = {"id", "tenant_id", "created_at", "created_by", "updated_at", "updated_by", "row_version", "snapshot"}
# Stock balances move with every sale; the movement ledger already records that.
QUIET_FIELDS = {"Lot": {"current_qty"}}
CONTACT_FIELDS = {"phone", "email", "contact_phone", "recipient_phone", "delivery_address", "payload", "delivery_meta", "recipient_ref"}


def bind_actor(session: Any, login_name: str, user_id: uuid.UUID, outlet_id: uuid.UUID | None) -> None:
    session.info[ACTOR_KEY] = (login_name, user_id, outlet_id)


def _value(key: str, value: Any) -> Any:
    if value is None:
        return None
    if key in CONTACT_FIELDS:
        return "[CONTACT DETAILS OMITTED]"
    return value


@event.listens_for(Session, "after_flush")
def _write_audit(session: Session, _flush_context) -> None:
    actor = session.info.get(ACTOR_KEY)
    if actor is None:
        return
    from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent
    from app.services.common import sanitize_audit_payload

    login_name, user_id, active_outlet = actor
    now = datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    for kind, objects in (("CREATED", session.new), ("UPDATED", session.dirty), ("DELETED", session.deleted)):
        for obj in objects:
            name = type(obj).__name__
            if name not in AUDITED:
                continue
            before: dict[str, Any] = {}
            after: dict[str, Any] = {}
            state = inspect(obj)
            quiet = SKIPPED_FIELDS | QUIET_FIELDS.get(name, set())
            for attr in state.mapper.column_attrs:
                key = attr.key
                if key in quiet:
                    continue
                if kind == "UPDATED":
                    hist = state.attrs[key].history
                    if not hist.has_changes():
                        continue
                    old = hist.deleted[0] if hist.deleted else None
                    new = hist.added[0] if hist.added else None
                    if old == new:
                        continue
                    before[key], after[key] = _value(key, old), _value(key, new)
                elif key in state.dict:
                    (before if kind == "DELETED" else after)[key] = _value(key, state.dict[key])
            if kind == "UPDATED" and not after:
                continue
            rows.append(
                {
                    "id": uuid.uuid4(),
                    "tenant_id": getattr(obj, "tenant_id", None) or obj.id,
                    "outlet_id": getattr(obj, "outlet_id", None) or (obj.id if name == "Outlet" else active_outlet),
                    "created_at": now,
                    "created_by": user_id,
                    "actor_ref": login_name,
                    "action_code": f"{obj.__tablename__.upper()}_{kind}"[:64],
                    "source_ref": str(obj.id),
                    "occurred_at": now,
                    "before_after": sanitize_audit_payload({"before": before, "after": after}),
                }
            )
    if rows:
        session.connection().execute(AuditEvent.__table__.insert(), rows)
