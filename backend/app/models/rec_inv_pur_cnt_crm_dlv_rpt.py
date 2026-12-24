from datetime import date, datetime
from decimal import Decimal
import uuid
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import DocMixin, LedgerMixin, MasterMixin, utcnow


# ─── M10 Ingredients and Outlet Stock (ingredients, locations, lots, movements)

class Ingredient(Base, MasterMixin):
    __tablename__ = "ingredients"
    __table_args__ = (UniqueConstraint("tenant_id", "sku", name="uq_ingredient_sku"),)

    sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    name_km: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    base_unit: Mapped[str] = mapped_column(String(16), nullable=False)  # g | ml | pcs
    purchase_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="pack")
    reorder_level: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    average_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    purchase_pack: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("1"))
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Location(Base, MasterMixin):
    __tablename__ = "locations"
    __table_args__ = (UniqueConstraint("outlet_id", "location_code", name="uq_outlet_location_code"),)

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    location_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    location_type: Mapped[str] = mapped_column(String(32), nullable=False)  # store | prep | quarantine | transit
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Lot(Base, MasterMixin):
    __tablename__ = "lots"

    ingredient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("ingredients.id"), nullable=False, index=True)
    location_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=False, index=True)
    lot_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expiry: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    state_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True, default="eligible")  # eligible | quarantined | expired
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    eligible_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    current_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))


class Movement(Base, LedgerMixin):
    __tablename__ = "movements"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("lots.id"), nullable=False, index=True)
    signed_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    reversal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("movements.id"), nullable=True, index=True)


# ─── M09 Recipes and Batch Preparation (recipes, components, prep_batches, usage_events)

class Recipe(Base, MasterMixin):
    __tablename__ = "recipes"

    variant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("variants.id"), nullable=True, index=True)
    output_ingredient_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("ingredients.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="Standard Recipe")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    servings: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("1"))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    yield_unit: Mapped[str] = mapped_column(String(24), nullable=False, default="serving")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="published")  # draft | published | retired


class Component(Base, MasterMixin):
    __tablename__ = "components"

    recipe_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("recipes.id"), nullable=False, index=True)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("ingredients.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    loss_factor: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))


class PrepBatch(Base, DocMixin):
    __tablename__ = "prep_batches"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    recipe_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("recipes.id"), nullable=False, index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=True)
    output_lot_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("lots.id"), nullable=True, index=True)
    planned_yield: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    actual_yield: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))


class UsageEvent(Base, LedgerMixin):
    __tablename__ = "usage_events"
    __table_args__ = (UniqueConstraint("tenant_id", "event_key", name="uq_usage_event_key"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    ticket_item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("ticket_items.id"), nullable=True, index=True)
    batch_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("prep_batches.id"), nullable=True, index=True)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("ingredients.id"), nullable=False, index=True)
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("lots.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    event_key: Mapped[str] = mapped_column(String(160), nullable=False)
    component_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("components.id"), nullable=True, index=True)
    movement_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("movements.id"), nullable=False, index=True)


# ─── M11 Purchasing and Branch Transfers (suppliers, purchase_orders, goods_receipts, transfers)

class Supplier(Base, MasterMixin):
    __tablename__ = "suppliers"
    __table_args__ = (UniqueConstraint("tenant_id", "supplier_code", name="uq_supplier_code"),)

    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    suspended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class PurchaseOrder(Base, DocMixin):
    __tablename__ = "purchase_orders"

    supplier_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("suppliers.id"), nullable=False, index=True)
    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    expected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    ordered_lines: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)


class GoodsReceipt(Base, DocMixin):
    __tablename__ = "goods_receipts"
    __table_args__ = (UniqueConstraint("tenant_id", "supplier_ref", name="uq_grn_supplier_ref"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    purchase_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_orders.id"), nullable=False, index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=True)
    supplier_ref: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    accepted_lines: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))


class Transfer(Base, DocMixin):
    __tablename__ = "transfers"

    from_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=False, index=True)
    to_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=False, index=True)
    transit_location_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=True)
    dispatched_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    received_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    lines: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    received_lines: Mapped[list | None] = mapped_column(JSON, nullable=True)
    discrepancy_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


# ─── M12 Waste and Stock Counts (waste, counts, count_lines, adjustments) ────

class Waste(Base, MasterMixin):
    __tablename__ = "waste"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    lot_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("lots.id"), nullable=False, index=True)
    ticket_item_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("ticket_items.id"), nullable=True, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_code: Mapped[str] = mapped_column(String(16), nullable=False, default="g")
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    already_issued: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    cost_amount: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))


class Count(Base, DocMixin):
    __tablename__ = "counts"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    location_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("locations.id"), nullable=False, index=True)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    counted_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    scope_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True, default="FULL_LOCATION")
    blind_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    snapshot_balances: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class CountLine(Base, MasterMixin):
    __tablename__ = "count_lines"

    count_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("counts.id"), nullable=False, index=True)
    ingredient_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("ingredients.id"), nullable=False, index=True)
    counted_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    expected_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    variance_qty: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=Decimal("0"))
    pass_no: Mapped[int] = mapped_column(Integer, nullable=False, index=True, default=1)
    observer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)


class Adjustment(Base, DocMixin):
    __tablename__ = "adjustments"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("count_lines.id"), nullable=False, index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    delta: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    movement_ref: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)


# ─── M13 Customers and Loyalty (customers, loyalty_rules, point_events, consents)

class Customer(Base, MasterMixin):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "customer_no", name="uq_customer_no"),)

    customer_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    locale: Mapped[str] = mapped_column(String(12), nullable=False, default="en")
    points_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    merged_to: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("customers.id"), nullable=True, index=True)
    duplicate_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class LoyaltyRule(Base, MasterMixin):
    __tablename__ = "loyalty_rules"

    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Standard Net Spend Points")
    points_per_unit: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("1"))
    minimum_spend: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("1"))
    exclude_service_and_tax: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rounding_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="floor")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PointEvent(Base, LedgerMixin):
    __tablename__ = "point_events"
    __table_args__ = (UniqueConstraint("tenant_id", "event_key", name="uq_point_event_key"),)

    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("customers.id"), nullable=False, index=True)
    check_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    points: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)  # award | redeem | reverse
    event_key: Mapped[str] = mapped_column(String(160), nullable=False)
    rule_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("loyalty_rules.id"), nullable=False, index=True)


class Consent(Base, MasterMixin):
    __tablename__ = "consents"

    customer_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("customers.id"), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(48), nullable=False)  # pickup_notice | promotional
    channel: Mapped[str] = mapped_column(String(32), nullable=False)  # sms | telegram | email
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)


# ─── M14 Pickup and Delivery (channel_orders, pickup_queue, dispatches, partner_settlements)

class ChannelOrder(Base, MasterMixin):
    __tablename__ = "channel_orders"
    __table_args__ = (
        UniqueConstraint("outlet_id", "partner_code", "external_ref", name="uq_channel_order_partner_ref"),
    )

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=True, index=True)
    partner_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    external_ref: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    promised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_review")  # pending_review | review_required | accepted | rejected
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class PickupQueue(Base, MasterMixin):
    __tablename__ = "pickup_queue"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    public_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    counter_label: Mapped[str] = mapped_column(String(48), nullable=False, default="Counter 1")
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="preparing")  # preparing | ready | collected
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class Dispatch(Base, DocMixin):
    __tablename__ = "dispatches"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    courier_ref: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    promised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proof_ref: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)


class PartnerSettlement(Base, MasterMixin):
    __tablename__ = "partner_settlements"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    channel_order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("channel_orders.id"), nullable=False, index=True)
    gross: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    fee: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    net: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    received: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    shortage: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")  # pending | reconciled | exception


# ─── M16 Reporting and Audit (report_runs, audit_events, imports, device_jobs)

class ReportRun(Base, MasterMixin):
    __tablename__ = "report_runs"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    report_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    filters: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class AuditEvent(Base, LedgerMixin):
    __tablename__ = "audit_events"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    actor_ref: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    action_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    source_ref: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    before_after: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)


class ImportBatch(Base, DocMixin):
    __tablename__ = "imports"

    source_digest: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    batch_type: Mapped[str] = mapped_column(String(48), nullable=False)  # menu | recipes | inventory
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payload: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    validation_report: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class DeviceJob(Base, MasterMixin):
    __tablename__ = "device_jobs"
    __table_args__ = (UniqueConstraint("tenant_id", "operation_key", name="uq_device_job_op_key"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    terminal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("terminals.id"), nullable=True, index=True)
    station_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("stations.id"), nullable=True, index=True)
    source_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    job_type: Mapped[str] = mapped_column(String(48), nullable=False)  # receipt_print | station_ticket | fallback_print | drawer_kick
    operation_key: Mapped[str] = mapped_column(String(160), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
