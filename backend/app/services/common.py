from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from typing import Any
import uuid
from zoneinfo import ZoneInfo
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.models.bil_pay_fin import Journal
from app.models.iam_mnu_prc import DocumentSequence, IdempotencyRecord
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import AuditEvent

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "totp_secret",
    "card_number",
    "pan",
    "cvv",
    "cvc",
    "pin",
    "credential",
    "api_key",
}

CONTROL_ACCOUNTS: dict[str, str] = {
    "101": "Cash",
    "102": "QR clearing",
    "103": "Partner receivable",
    "130": "Inventory",
    "201": "Supplier payable",
    "301": "Opening balances",
    "400": "Menu sales",
    "501": "Food and beverage cost",
    "502": "Platform fee",
    "503": "Waste",
    "205": "Tax & service payable",
}

UNIT_CONVERSIONS: dict[tuple[str, str], Decimal] = {
    ("g", "g"): Decimal("1"),
    ("kg", "g"): Decimal("1000"),
    ("mg", "g"): Decimal("0.001"),
    ("g", "kg"): Decimal("0.001"),
    ("kg", "kg"): Decimal("1"),
    ("ml", "ml"): Decimal("1"),
    ("l", "ml"): Decimal("1000"),
    ("L", "ml"): Decimal("1000"),
    ("ml", "l"): Decimal("0.001"),
    ("ml", "L"): Decimal("0.001"),
    ("l", "l"): Decimal("1"),
    ("L", "L"): Decimal("1"),
    ("pcs", "pcs"): Decimal("1"),
    ("ea", "pcs"): Decimal("1"),
    ("each", "pcs"): Decimal("1"),
    ("pcs", "ea"): Decimal("1"),
    ("serving", "serving"): Decimal("1"),
}


def q_money(val: Decimal | float | int | str, places: str = "0.01") -> Decimal:
    return Decimal(str(val)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def q_qty(val: Decimal | float | int | str) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def convert_to_base_unit(qty: Decimal | float | int | str, from_unit: str, base_unit: str) -> Decimal:
    fu = from_unit.strip()
    bu = base_unit.strip()
    factor = UNIT_CONVERSIONS.get((fu, bu)) or UNIT_CONVERSIONS.get((fu.lower(), bu.lower()))
    if factor is None:
        raise AppError(
            422,
            "INCOMPATIBLE_UNIT",
            f"Cannot convert '{from_unit}' to ingredient base unit '{base_unit}' without an approved conversion (FR-076 / BR-REC-02).",
        )
    return q_qty(Decimal(str(qty)) * factor)


def compute_trading_date(
    instant: datetime | None = None,
    zone_name: str = "Asia/Phnom_Penh",
    cutoff_hhmm: str = "04:00",
) -> date:
    """
    FR-001 / FR-122 / BR-IAM-01 / NFR-28 / TS-075:
    With a 04:00 cutoff:
      - 03:59:59 local belongs to preceding trading date
      - 04:00:00 local belongs to current calendar date
    """
    ts = instant or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(zone_name)
    except Exception:
        tz = ZoneInfo("Asia/Phnom_Penh")
    local_dt = ts.astimezone(tz)
    parts = (cutoff_hhmm or "04:00").split(":")
    ch = int(parts[0])
    cm = int(parts[1]) if len(parts) > 1 else 0
    cs = int(parts[2]) if len(parts) > 2 else 0
    cutoff_t = time(ch, cm, cs)
    if local_dt.time() < cutoff_t:
        return (local_dt - timedelta(days=1)).date()
    return local_dt.date()


async def next_document_number(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    outlet_code: str,
    doc_type: str,
    period_key: str | None = None,
    width: int = 4,
    custom_format: str | None = None,
) -> str:
    pkey = period_key or str(datetime.now(timezone.utc).year)
    stmt = (
        select(DocumentSequence)
        .where(
            DocumentSequence.tenant_id == tenant_id,
            DocumentSequence.outlet_code == outlet_code,
            DocumentSequence.doc_type == doc_type,
            DocumentSequence.period_key == pkey,
        )
        .with_for_update()
    )
    seq = (await db.execute(stmt)).scalar_one_or_none()
    if seq is None:
        seq = DocumentSequence(
            tenant_id=tenant_id,
            outlet_code=outlet_code,
            doc_type=doc_type,
            period_key=pkey,
            current_value=1,
        )
        db.add(seq)
        await db.flush()
        num = 1
    else:
        seq.current_value += 1
        await db.flush()
        num = seq.current_value

    if custom_format == "pickup":
        return f"A{num:03d}"
    if custom_format == "receipt":
        return f"{outlet_code}-RCP-{pkey}-{num:06d}"
    return f"{outlet_code}-{doc_type}-{pkey}-{num:0{width}d}"


def _normalize_hash(payload: Any) -> str:
    canonical = json.dumps(payload or {}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def check_idempotency(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    operation: str,
    idempotency_key: str | None,
    payload: Any,
) -> dict[str, Any] | None:
    if not idempotency_key:
        return None
    digest = _normalize_hash(payload)
    existing = (
        await db.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.operation == operation,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if existing.payload_hash != digest:
        raise AppError(
            409,
            "IDEMPOTENCY_CONFLICT",
            "Idempotency-Key was already used with different business parameters (SEC-13).",
        )
    return existing.response_body


async def save_idempotency(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    operation: str,
    idempotency_key: str | None,
    payload: Any,
    response_body: dict[str, Any],
    status_code: int = 200,
) -> None:
    if not idempotency_key:
        return
    existing = (
        await db.execute(
            select(IdempotencyRecord).where(
                IdempotencyRecord.tenant_id == tenant_id,
                IdempotencyRecord.operation == operation,
                IdempotencyRecord.idempotency_key == idempotency_key,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return
    rec = IdempotencyRecord(
        tenant_id=tenant_id,
        created_by=user_id,
        operation=operation,
        idempotency_key=idempotency_key,
        payload_hash=_normalize_hash(payload),
        status_code=status_code,
        response_body=response_body,
    )
    db.add(rec)
    await db.flush()


def sanitize_audit_payload(data: Any) -> Any:
    """FR-132 / SEC-28: Strip secrets, payment credentials, and reusable tokens."""
    if isinstance(data, dict):
        cleaned: dict[str, Any] = {}
        for k, v in data.items():
            kl = str(k).lower()
            if kl in SENSITIVE_KEYS or any(sk in kl for sk in ("secret", "password", "card_number", "cvv", "token")):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = sanitize_audit_payload(v)
        return cleaned
    if isinstance(data, list):
        return [sanitize_audit_payload(i) for i in data]
    if isinstance(data, (Decimal, uuid.UUID, datetime, date)):
        return str(data)
    return data


async def record_audit_event(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor_ref: str,
    action_code: str,
    source_ref: str,
    before_after: dict[str, Any],
    outlet_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> AuditEvent:
    ev = AuditEvent(
        tenant_id=tenant_id,
        outlet_id=outlet_id,
        created_by=created_by,
        actor_ref=actor_ref,
        action_code=action_code,
        source_ref=source_ref,
        occurred_at=datetime.now(timezone.utc),
        before_after=sanitize_audit_payload(before_after),
    )
    db.add(ev)
    await db.flush()
    return ev


async def post_balanced_journal(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    outlet_id: uuid.UUID | None,
    event_ref: str,
    currency: str,
    posting_date: date,
    lines: list[dict[str, Any]],
    created_by: uuid.UUID | None = None,
) -> list[Journal]:
    """
    FR-127 / FR-128 / Appendix F:
    - Balances debit == credit within one currency.
    - Preserves original journal row IDs if the same event_ref + currency is re-exported/re-posted.
    """
    existing = (
        await db.execute(
            select(Journal)
            .where(
                Journal.tenant_id == tenant_id,
                Journal.event_ref == event_ref,
                Journal.currency == currency,
            )
            .order_by(Journal.created_at.asc())
        )
    ).scalars().all()
    if existing:
        return list(existing)

    total_dr = sum((Decimal(str(l.get("debit", 0))) for l in lines), Decimal("0"))
    total_cr = sum((Decimal(str(l.get("credit", 0))) for l in lines), Decimal("0"))
    if q_money(total_dr, "0.0001") != q_money(total_cr, "0.0001") or total_dr <= Decimal("0"):
        raise AppError(
            422,
            "UNBALANCED_JOURNAL",
            f"Journal event {event_ref} is not balanced in {currency}: DR={total_dr} vs CR={total_cr} (FR-127).",
        )

    created_rows: list[Journal] = []
    for l in lines:
        dr = q_money(l.get("debit", 0), "0.0001")
        cr = q_money(l.get("credit", 0), "0.0001")
        if dr == Decimal("0") and cr == Decimal("0"):
            continue
        code = str(l["account_code"])
        row = Journal(
            tenant_id=tenant_id,
            outlet_id=outlet_id,
            created_by=created_by,
            event_ref=event_ref,
            account_code=code,
            account_name=l.get("account_name") or CONTROL_ACCOUNTS.get(code, code),
            debit=dr,
            credit=cr,
            currency=currency,
            posting_date=posting_date,
            description=str(l.get("description", event_ref)),
        )
        db.add(row)
        created_rows.append(row)
    await db.flush()
    return created_rows
