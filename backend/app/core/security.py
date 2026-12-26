from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
import bcrypt
from jose import JWTError, jwt
import pyotp
from app.core.config import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


# The password of the seeded accounts. It is in the public documentation, so it protects nothing.
DEMO_PASSWORD = "Admin@2026!"


def is_demo_password(password: str) -> bool:
    return not settings.ALLOW_DEMO_LOGINS and password == DEMO_PASSWORD


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def temporary_password() -> str:
    """Easy to read out: no letters or digits that look alike. About 57 bits, for one sign-in."""
    signs = "abcdefghjkmnpqrstuvwxyz23456789"
    while True:
        text = "".join(secrets.choice(signs) for _ in range(12))
        if not text.isalpha() and not text.isdigit():
            return f"{text[:4]}-{text[4:8]}-{text[8:]}"


def create_access_token(
    subject: str,
    extra_claims: dict[str, Any] | None = None,
    expires_minutes: int | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "type": "access",
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_mfa_challenge_token(user_id: str, outlet_id: str | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "outlet_id": outlet_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
        "type": "mfa_challenge",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_password_change_token(user_id: str, password_hash: str, mfa_verified: bool, outlet_id: str | None = None) -> str:
    """Lets a person who knows a temporary password choose their own, and nothing else. It stops working once the password changed."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "outlet_id": outlet_id,
        "mfa_verified": mfa_verified,
        "pw": hashlib.sha256(password_hash.encode()).hexdigest()[:24],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
        "type": "password_change",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(48)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return raw, digest


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def decode_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise ValueError("Invalid or expired token") from exc


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def get_totp_uri(secret: str, username: str) -> str:
    return pyotp.totp.TOTP(secret).provisioning_uri(
        name=username,
        issuer_name="ICT BMC CFMS-POS",
    )


def verify_totp_code(secret: str, code: str) -> bool:
    if not secret or not code:
        return False
    totp = pyotp.TOTP(secret)
    return bool(totp.verify(code.strip(), valid_window=1))
