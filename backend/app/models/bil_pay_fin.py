from datetime import date, datetime
from decimal import Decimal
import uuid
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import DocMixin, LedgerMixin, MasterMixin, utcnow


# ─── M07 Checks, Splitting and Receipts (checks, check_lines, splits, receipts)

class Check(Base, DocMixin):
    __tablename__ = "checks"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    discount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    service: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    tax: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    paid_total: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    balance_due: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=True, index=True)
    seat_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pricing_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class CheckLine(Base, MasterMixin):
    __tablename__ = "check_lines"

    check_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("order_lines.id"), nullable=False, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    gross: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    net: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    allocated_discount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))


class Split(Base, MasterMixin):
    __tablename__ = "splits"

    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    split_method: Mapped[str] = mapped_column(String(32), nullable=False)  # equal | by_seat | by_item | by_amount
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    committed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reversed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reverse_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class Receipt(Base, MasterMixin):
    __tablename__ = "receipts"
    __table_args__ = (UniqueConstraint("tenant_id", "receipt_no", name="uq_receipt_no"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    check_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    receipt_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    locale: Mapped[str] = mapped_column(String(12), nullable=False, default="en")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    template_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_final: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reprint_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# ─── M08 Payments and Refunds (tenders, payment_events, refunds, fx_rates) ───

class FxRate(Base, MasterMixin):
    __tablename__ = "fx_rates"

    from_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    to_currency: Mapped[str] = mapped_column(String(8), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Tender(Base, DocMixin):
    __tablename__ = "tenders"
    __table_args__ = (UniqueConstraint("tenant_id", "operation_key", name="uq_tender_operation_key"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    check_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("shifts.id"), nullable=False, index=True)
    method: Mapped[str] = mapped_column(String(32), nullable=False)  # cash | qr | card
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    received: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    applied: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)  # in check currency
    tender_currency_applied: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    change_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    operation_key: Mapped[str] = mapped_column(String(128), nullable=False)
    fx_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("fx_rates.id"), nullable=True, index=True)
    fx_rate_snapshot: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("1"))
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)


class PaymentEvent(Base, LedgerMixin):
    __tablename__ = "payment_events"
    __table_args__ = (UniqueConstraint("tenant_id", "event_key", name="uq_payment_event_key"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    tender_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("tenders.id"), nullable=True, index=True)
    provider_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_key: Mapped[str] = mapped_column(String(128), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    resolution_code: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class Refund(Base, DocMixin):
    __tablename__ = "refunds"
    __table_args__ = (UniqueConstraint("tenant_id", "operation_key", name="uq_refund_operation_key"),)

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    tender_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("tenders.id"), nullable=False, index=True)
    check_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("checks.id"), nullable=False, index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    operation_key: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)


# ─── M15 Shift Close and Accounting (shifts, cash_entries, closings, journals)

class Shift(Base, DocMixin):
    __tablename__ = "shifts"
    __table_args__ = (
        Index(
            "uq_live_shift_per_drawer",
            "terminal_id",
            "currency",
            unique=True,
            postgresql_where=text("status IN ('open', 'counted')"),
            sqlite_where=text("status IN ('open', 'counted')"),
        ),
    )

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    terminal_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("terminals.id"), nullable=False, index=True)
    cashier_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    float_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)


class CashEntry(Base, LedgerMixin):
    __tablename__ = "cash_entries"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("shifts.id"), nullable=False, index=True)
    tender_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("tenders.id"), nullable=True, index=True)
    signed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # sale | refund | payout | paid_in | drop | reversal
    event_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)


class Closing(Base, MasterMixin):
    __tablename__ = "closings"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("shifts.id"), nullable=False, index=True)
    expected: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    counted: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    difference: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    disposition_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)


class Journal(Base, LedgerMixin):
    __tablename__ = "journals"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    event_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    account_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    account_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    debit: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    credit: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    posting_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    exported: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
