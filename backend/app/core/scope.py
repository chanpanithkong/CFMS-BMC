"""
SEC-01 / SEC-02: tenant and outlet boundary enforced on every ORM read of an authenticated request.

`get_current_user` stores the caller's tenant and permitted outlets on the session. Every SELECT issued through that
session then only sees rows of that tenant and of those outlets, including child rows (order lines, ticket items, check
lines ...) that carry no outlet of their own. A record of another outlet therefore behaves as "not found".
"""
from typing import Any
import uuid
from sqlalchemy import event, or_, select
from sqlalchemy.orm import Session, with_loader_criteria

SCOPE_KEY = "outlet_scope_options"

# Not limited by outlet: grants and terminals are administered across outlets by the administrator, locations are needed
# to name the other end of a branch transfer, notifications are filtered by their own endpoint.
UNSCOPED = {"Grant", "Terminal", "AuthSession", "Location", "Notification", "Attachment"}

# child model -> (foreign key on the child, parent model)
CHILD_OF = {
    "SeatAllocation": ("session_id", "TableSession"),
    "OrderLine": ("order_id", "Order"),
    "Handoff": ("order_id", "Order"),
    "TicketItem": ("ticket_id", "Ticket"),
    "CheckLine": ("check_id", "Check"),
    "Split": ("source_id", "Check"),
    "CountLine": ("count_id", "Count"),
}
# grandchild model -> (foreign key, child model, child foreign key, parent model)
GRANDCHILD_OF = {
    "LineOption": ("line_id", "OrderLine", "order_id", "Order"),
    "Override": ("line_id", "OrderLine", "order_id", "Order"),
    "Remake": ("ticket_item_id", "TicketItem", "ticket_id", "Ticket"),
}


def _classes() -> dict[str, type]:
    from app.core.database import Base

    return {m.class_.__name__: m.class_ for m in Base.registry.mappers}


def build_scope_options(tenant_id: uuid.UUID, outlet_ids: list[uuid.UUID]) -> list[Any]:
    classes = _classes()
    ids = list(outlet_ids)
    options: list[Any] = []

    def parent_ids(parent: str):
        t = classes[parent].__table__
        return select(t.c.id).where(t.c.tenant_id == tenant_id, or_(t.c.outlet_id.in_(ids), t.c.outlet_id.is_(None)))

    for name, cls in classes.items():
        cols = cls.__table__.c
        if "tenant_id" not in cols:
            continue
        criteria = cls.tenant_id == tenant_id
        if "outlet_id" in cols and name not in UNSCOPED:
            criteria = criteria & or_(cls.outlet_id.in_(ids), cls.outlet_id.is_(None))
        elif name in CHILD_OF:
            fk, parent = CHILD_OF[name]
            criteria = criteria & getattr(cls, fk).in_(parent_ids(parent))
        elif name in GRANDCHILD_OF:
            fk, child, child_fk, parent = GRANDCHILD_OF[name]
            ct = classes[child].__table__
            criteria = criteria & getattr(cls, fk).in_(select(ct.c.id).where(ct.c[child_fk].in_(parent_ids(parent))))
        elif name == "Lot":
            lt = classes["Location"].__table__
            criteria = criteria & cls.location_id.in_(
                select(lt.c.id).where(lt.c.tenant_id == tenant_id, or_(lt.c.outlet_id.in_(ids), lt.c.location_type == "transit"))
            )
        options.append(with_loader_criteria(cls, criteria, include_aliases=True))
    return options


def bind_scope(session: Any, tenant_id: uuid.UUID, outlet_ids: list[uuid.UUID]) -> None:
    session.info[SCOPE_KEY] = build_scope_options(tenant_id, outlet_ids)


@event.listens_for(Session, "do_orm_execute")
def _apply_scope(state) -> None:
    options = state.session.info.get(SCOPE_KEY)
    if (
        options
        and state.is_select
        and not state.is_column_load
        and not state.is_relationship_load
        and not state.execution_options.get("all_outlets")
    ):
        state.statement = state.statement.options(*options)
