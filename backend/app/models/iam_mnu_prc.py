from datetime import date, datetime
from decimal import Decimal
import uuid
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, Uuid, false as sa_false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import LedgerMixin, MasterMixin, utcnow


# ─── Enterprise Support Tables ─────────────────────────────────────────────

class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_km: Mapped[str] = mapped_column(String(200), nullable=False, default="ក្រុមហ៊ុន ICT BMC កាហ្វេ និងភោជនីយដ្ឋាន")
    tax_id: Mapped[str] = mapped_column(String(64), nullable=False, default="K001-202600889")
    phone: Mapped[str] = mapped_column(String(64), nullable=False, default="+855 23 999 888")
    email: Mapped[str] = mapped_column(String(120), nullable=False, default="ops@ictbmc-cafe.com.kh")
    address: Mapped[str] = mapped_column(String(300), nullable=False, default="St. 310, BKK1, Phnom Penh, Cambodia")
    default_zone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Phnom_Penh")
    trading_cutoff: Mapped[str] = mapped_column(String(10), nullable=False, default="04:00")
    base_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    secondary_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="KHR")
    usd_to_khr_rate: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("4000.0000"))
    cashier_discount_ceiling: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("1.0000"))
    idle_lock_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    receipt_footer_en: Mapped[str] = mapped_column(String(255), nullable=False, default="Thank you for visiting ICT BMC Café!")
    receipt_footer_km: Mapped[str] = mapped_column(String(255), nullable=False, default="សូមអរគុណសម្រាប់ការអញ្ជើញមកកាន់ ICT BMC កាហ្វេ!")
    require_admin_2fa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class RolePermission(Base, MasterMixin):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("tenant_id", "role_code", "module_code", name="uq_role_module_perm"),)

    role_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    module_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    can_view: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_create: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_update: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_delete: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_approve: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_execute: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_export: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    can_manage: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class AuthSession(Base, LedgerMixin):
    __tablename__ = "auth_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    refresh_token_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    family_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    terminal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="127.0.0.1")
    user_agent: Mapped[str] = mapped_column(String(255), nullable=False, default="Browser")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginHistory(Base, LedgerMixin):
    __tablename__ = "login_history"

    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    login_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="127.0.0.1")
    user_agent: Mapped[str] = mapped_column(String(255), nullable=False, default="Browser")
    detail: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class DocumentSequence(Base):
    __tablename__ = "document_sequences"
    __table_args__ = (
        UniqueConstraint("tenant_id", "outlet_code", "doc_type", "period_key", name="uq_doc_sequence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    outlet_code: Mapped[str] = mapped_column(String(24), nullable=False)
    doc_type: Mapped[str] = mapped_column(String(32), nullable=False)
    period_key: Mapped[str] = mapped_column(String(24), nullable=False)
    current_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class IdempotencyRecord(Base, LedgerMixin):
    __tablename__ = "idempotency_records"
    __table_args__ = (
        UniqueConstraint("tenant_id", "operation", "idempotency_key", name="uq_idempotency_op_key"),
    )

    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    payload_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    response_body: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class Attachment(Base, MasterMixin):
    __tablename__ = "attachments"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    object_key: Mapped[str] = mapped_column(String(300), nullable=False, unique=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)


class Notification(Base, MasterMixin):
    __tablename__ = "notifications"

    outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True, index=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="info")
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="operations")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    href: Mapped[str] = mapped_column(String(200), nullable=False, default="/")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MessageChannel(Base, MasterMixin):
    """One way to send staff alerts out of the system: telegram, webhook, sms or email."""

    __tablename__ = "message_channels"
    __table_args__ = (UniqueConstraint("tenant_id", "kind", name="uq_message_channel_kind"),)

    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Only alerts raised after this moment are sent, so switching a channel on never sends old ones.
    active_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    secret_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    categories: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class MessageDelivery(Base, MasterMixin):
    """INT-05: the outcome of every message, one row per alert, channel and recipient."""

    __tablename__ = "message_deliveries"
    __table_args__ = (UniqueConstraint("notification_id", "kind", "recipient", name="uq_message_delivery_once"),)

    notification_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("notifications.id"), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient: Mapped[str] = mapped_column(String(300), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)  # queued | sending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)


# ─── M01 Outlet Administration (outlets, terminals, users, grants) ─────────

class Outlet(Base, MasterMixin):
    __tablename__ = "outlets"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_outlet_code"),)

    code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    name_km: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    zone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Phnom_Penh")
    trading_cutoff: Mapped[str] = mapped_column(String(10), nullable=False, default="04:00")
    base_currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    address: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    phone: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    counter_service_policy: Mapped[str] = mapped_column(String(24), nullable=False, default="prepay")
    table_service_policy: Mapped[str] = mapped_column(String(24), nullable=False, default="postpay")
    # Name of the picture with the KHQR code of this outlet, shown to guests who pay
    khqr_picture: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Terminal(Base, MasterMixin):
    __tablename__ = "terminals"
    __table_args__ = (UniqueConstraint("tenant_id", "terminal_code", name="uq_terminal_code"),)

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    terminal_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="POS Register")
    printer_profile: Mapped[str] = mapped_column(String(120), nullable=False, default="ESC_POS_80MM")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    paired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class User(Base, MasterMixin):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("tenant_id", "login_name", name="uq_user_login_name"),)

    login_name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    full_name_km: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discount_ceiling: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("1.0000"))
    default_outlet_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    disable_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Someone else chose the password: the person must choose their own at the next sign-in
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa_false())


class UserPin(Base, MasterMixin):
    """The PIN of one person for quick sign-in. Kept apart from users, so it is never sent with a user record."""

    __tablename__ = "user_pins"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, unique=True)
    pin_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PinDevice(Base, LedgerMixin):
    """One person on one shared device. The row exists only after that person used the password there."""

    __tablename__ = "pin_devices"
    __table_args__ = (UniqueConstraint("device_hash", "user_id", name="uq_pin_device_user"),)

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    device_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class CustomerScreen(Base, LedgerMixin):
    """A display that faces the guest. It has no account: its token only reads what the till shows on it."""

    __tablename__ = "customer_screens"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    # The code is used once; the token takes its place
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    code_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    check_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    method: Mapped[str | None] = mapped_column(String(16), nullable=True)
    shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Grant(Base, MasterMixin):
    __tablename__ = "grants"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    role_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


# ─── M02 Menu and Modifiers (menu_items, variants, modifier_groups, options) ─

class MenuItem(Base, MasterMixin):
    __tablename__ = "menu_items"
    __table_args__ = (UniqueConstraint("tenant_id", "sku", name="uq_menu_item_sku"),)

    sku: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    label_en: Mapped[str] = mapped_column(String(200), nullable=False)
    label_km: Mapped[str] = mapped_column(String(200), nullable=False)
    station_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("stations.id"), nullable=False, index=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    category_sort: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    availability: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Name of the picture, shown at /api/v1/menu-photos/{photo}
    photo: Mapped[str | None] = mapped_column(String(32), nullable=True)


class Variant(Base, MasterMixin):
    __tablename__ = "variants"
    __table_args__ = (UniqueConstraint("item_id", "size_code", name="uq_variant_item_size"),)

    item_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("menu_items.id"), nullable=False, index=True)
    size_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    label_en: Mapped[str] = mapped_column(String(120), nullable=False, default="Regular")
    label_km: Mapped[str] = mapped_column(String(120), nullable=False, default="ធម្មតា")
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    barcode: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class OutletSoldOut(Base, LedgerMixin):
    """A size that ran out at one outlet. The other outlets keep selling it."""

    __tablename__ = "outlet_sold_out"
    __table_args__ = (UniqueConstraint("outlet_id", "variant_id", name="uq_outlet_sold_out"),)

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False)
    variant_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("variants.id"), nullable=False)
    # The last trading day it counts for; empty means until somebody switches it back on
    business_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class ModifierGroup(Base, MasterMixin):
    __tablename__ = "modifier_groups"

    item_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("menu_items.id"), nullable=False, index=True)
    group_name: Mapped[str] = mapped_column(String(120), nullable=False)
    group_name_km: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    min_choices: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_choices: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Option(Base, MasterMixin):
    __tablename__ = "options"

    group_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("modifier_groups.id"), nullable=False, index=True)
    option_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    label_en: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    label_km: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    price_delta: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    ingredient_delta: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ─── M03 Prices, Deals and Charges (price_books, offers, charges, overrides) ─

class PriceBook(Base, MasterMixin):
    __tablename__ = "price_books"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="Standard Counter Price Book")
    channel: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    prices: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Offer(Base, MasterMixin):
    __tablename__ = "offers"
    __table_args__ = (UniqueConstraint("tenant_id", "code", name="uq_offer_code"),)

    code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    name_km: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    eligibility: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    stacking_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True, default="EXCLUSIVE")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Charge(Base, MasterMixin):
    __tablename__ = "charges"

    outlet_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("outlets.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Service Charge")
    charge_type: Mapped[str] = mapped_column(String(32), nullable=False)  # service | tax
    basis: Mapped[str] = mapped_column(String(48), nullable=False, default="discounted_base")
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8), nullable=False, default=Decimal("0"))
    tax_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="exclusive")  # exclusive | inclusive
    published: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Override(Base, MasterMixin):
    __tablename__ = "overrides"

    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("order_lines.id"), nullable=False, index=True)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    override_type: Mapped[str] = mapped_column(String(32), nullable=False, default="discount")  # discount | price | comp
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    before_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    after_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0"))
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending | approved | rejected
