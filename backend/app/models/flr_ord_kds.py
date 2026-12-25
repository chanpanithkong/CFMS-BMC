from datetime import date, datetime
from decimal import Decimal
import uuid
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import DocMixin, MasterMixin, utcnow


# ─── M04 Tables and Guest Service (areas, dining_tables, table_sessions, seat_allocations)

class Area(Base, MasterMixin):
    __tablename__ = "areas"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_km: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    display_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DiningTable(Base, MasterMixin):
    __tablename__ = "dining_tables"

    area_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("areas.id"), nullable=False, index=True)
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=True, index=True)
    label: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    seats: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    map_position: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TableSession(Base, DocMixin):
    __tablename__ = "table_sessions"
    __table_args__ = (
        Index("uq_open_session_per_table", "table_id", unique=True, postgresql_where=text("status = 'open'"), sqlite_where=text("status = 'open'")),
    )

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=True, index=True)
    table_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("dining_tables.id"), nullable=False, index=True)
    server_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    guests: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    prior_session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("table_sessions.id"), nullable=True, index=True)
    origin_area_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    merged_session_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    capacity_warning_ack: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class SeatAllocation(Base, MasterMixin):
    __tablename__ = "seat_allocations"

    session_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("table_sessions.id"), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("order_lines.id"), nullable=False, index=True)
    seat_no: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)


# ─── M05 Order Entry and Fulfillment (orders, order_lines, line_options, handoffs)

class Order(Base, DocMixin):
    __tablename__ = "orders"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    terminal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("terminals.id"), nullable=False, index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("table_sessions.id"), nullable=True, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # dine_in | takeaway | delivery
    pickup_no: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("customers.id"), nullable=True, index=True)
    order_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    service_policy: Mapped[str] = mapped_column(String(24), nullable=False, default="prepay")  # prepay | postpay
    send_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    guest_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_meta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class OrderLine(Base, MasterMixin):
    __tablename__ = "order_lines"

    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("variants.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    recipe_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("recipes.id"), nullable=True, index=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    dietary_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sent_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prior_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    option_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    route_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    billable_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    is_comp: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    line_state: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft | sent | amended | voided


class LineOption(Base, MasterMixin):
    __tablename__ = "line_options"

    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("order_lines.id"), nullable=False, index=True)
    option_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("options.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("1"))
    price_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    preparation_text: Mapped[str] = mapped_column(String(200), nullable=False, default="")


class Handoff(Base, MasterMixin):
    __tablename__ = "handoffs"

    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    handoff_type: Mapped[str] = mapped_column(String(32), nullable=False, default="counter_pickup")
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    recipient_ref: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    item_refs: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


# ─── M06 Kitchen and Barista Display (stations, tickets, ticket_items, remakes)

class Station(Base, MasterMixin):
    __tablename__ = "stations"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False, default="BAR")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_km: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    device_profile: Mapped[str] = mapped_column(String(120), nullable=False, default="KDS_TOUCH_15")
    fallback_printer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    target_prep_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    display_online: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Ticket(Base, DocMixin):
    __tablename__ = "tickets"
    __table_args__ = (UniqueConstraint("tenant_id", "station_id", "send_key", name="uq_ticket_station_send_key"),)

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    station_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("stations.id"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    send_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    send_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    requires_note_ack: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fallback_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class TicketItem(Base, MasterMixin):
    __tablename__ = "ticket_items"
    __table_args__ = (UniqueConstraint("tenant_id", "attempt_key", name="uq_ticket_item_attempt_key"),)

    ticket_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("tickets.id"), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("order_lines.id"), nullable=False, index=True)
    line_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    state_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="queued")
    attempt_key: Mapped[str] = mapped_column(String(128), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    is_remake: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    item_display: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Remake(Base, MasterMixin):
    __tablename__ = "remakes"

    ticket_item_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("ticket_items.id"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    replacement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("ticket_items.id"), nullable=True, index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="requested")
