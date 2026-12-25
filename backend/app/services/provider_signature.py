"""
FR-067 / SEC-17: a payment confirmation counts only if the payment provider signed it.

The provider (or the gateway in front of it) signs the business fields with the shared secret PAYMENT_WEBHOOK_SECRET and
sends the hex HMAC-SHA256 in the X-Provider-Signature header. Staff cannot produce that signature, so a till cannot
confirm its own QR payment.
"""
from decimal import Decimal
import hashlib
import hmac
from typing import Any

from app.core.config import settings


def signed_text(event: dict[str, Any]) -> str:
    amount = Decimal(str(event.get("amount", "0"))).quantize(Decimal("0.01"))
    return "|".join(
        [
            str(event.get("merchant_code") or ""),
            str(event.get("provider_ref") or ""),
            str(event.get("event_key") or ""),
            str(amount),
            str(event.get("currency") or "").upper(),
            str(event.get("status") or "success").lower(),
        ]
    )


def sign_event(event: dict[str, Any], secret: str | None = None) -> str:
    key = secret if secret is not None else settings.PAYMENT_WEBHOOK_SECRET
    return hmac.new(key.encode("utf-8"), signed_text(event).encode("utf-8"), hashlib.sha256).hexdigest()


def signature_is_valid(event: dict[str, Any], signature: str | None) -> bool:
    if not settings.PAYMENT_WEBHOOK_SECRET or not signature:
        return False
    return hmac.compare_digest(sign_event(event), signature.strip().lower())
