import hashlib
import logging
import os
from pathlib import Path
import re
from urllib.parse import quote
import uuid
import boto3
from botocore.config import Config as BotoConfig

from app.core.config import settings
from app.core.exceptions import AppError

logger = logging.getLogger("cfms.storage")

ALLOWED_MIME_BY_EXT: dict[str, str] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


MAX_UPLOAD_BYTES = 15 * 1024 * 1024


def content_disposition(filename: str) -> str:
    """Header value that a file name cannot break out of; the full name goes in the encoded part."""
    name = os.path.basename(filename.replace("\\", "/"))
    plain = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    return f"inline; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


def _matches_magic_bytes(ext: str, data: bytes) -> bool:
    """SEC-004 / SEC-24: Binary magic-byte validation preventing spoofed extensions."""
    if not data or len(data) < 5:
        return False
    e = ext.lower()
    if e in {".jpg", ".jpeg"}:
        return data[:3] == b"\xff\xd8\xff"
    if e == ".png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if e == ".webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if e == ".pdf":
        return data[:5] == b"%PDF-"
    return False


def validate_upload_bytes(filename: str, data: bytes) -> tuple[str, str, str]:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_MIME_BY_EXT:
        raise AppError(
            400,
            "ERR_UNSUPPORTED_FILE_TYPE",
            f"Extension '{ext}' is not permitted. Allowed: .jpg, .jpeg, .png, .webp, .pdf.",
        )
    if not _matches_magic_bytes(ext, data):
        raise AppError(
            400,
            "ERR_INVALID_FILE_SIGNATURE",
            f"Uploaded binary header does not match '{ext}' magic bytes.",
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError(413, "ERR_FILE_TOO_LARGE", "Attachment exceeds 15 MB limit.")
    sha256 = hashlib.sha256(data).hexdigest()
    return ext, ALLOWED_MIME_BY_EXT[ext], sha256


def _get_s3_client(endpoint: str | None = None):
    ep = endpoint or settings.MINIO_ENDPOINT
    scheme = "https" if settings.MINIO_SECURE else "http"
    url = ep if ep.startswith("http") else f"{scheme}://{ep}"
    return boto3.client(
        "s3",
        endpoint_url=url,
        aws_access_key_id=settings.MINIO_ACCESS_KEY,
        aws_secret_access_key=settings.MINIO_SECRET_KEY,
        region_name="us-east-1",
        config=BotoConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=2,
            read_timeout=3,
            retries={"max_attempts": 1},
        ),
    )


def store_object(entity_type: str, filename: str, content_type: str, data: bytes) -> tuple[str, bool]:
    ext = Path(filename).suffix.lower()
    object_key = f"{entity_type}/{uuid.uuid4().hex}{ext}"

    # Always keep a deterministic local private artifact fallback
    local_root = Path(settings.LOCAL_STORAGE_DIR)
    local_path = local_root / object_key
    local_path.parent.mkdir(parents=True, exist_ok=True)
    local_path.write_bytes(data)

    minio_ok = False
    try:
        s3 = _get_s3_client(settings.MINIO_ENDPOINT)
        buckets = [b["Name"] for b in s3.list_buckets().get("Buckets", [])]
        if settings.MINIO_BUCKET not in buckets:
            s3.create_bucket(Bucket=settings.MINIO_BUCKET)
        s3.put_object(
            Bucket=settings.MINIO_BUCKET,
            Key=object_key,
            Body=data,
            ContentType=content_type,
        )
        minio_ok = True
    except Exception:
        minio_ok = False

    return object_key, minio_ok


def read_object_bytes(object_key: str) -> bytes:
    local_path = Path(settings.LOCAL_STORAGE_DIR) / object_key
    if local_path.exists():
        return local_path.read_bytes()
    try:
        s3 = _get_s3_client(settings.MINIO_ENDPOINT)
        resp = s3.get_object(Bucket=settings.MINIO_BUCKET, Key=object_key)
        return resp["Body"].read()
    except Exception as exc:
        raise AppError(404, "ATTACHMENT_OBJECT_MISSING", "Stored artifact bytes could not be retrieved.") from exc


def delete_object(object_key: str) -> None:
    """Best effort: a file that stays behind does no harm, a failed request would."""
    try:
        (Path(settings.LOCAL_STORAGE_DIR) / object_key).unlink(missing_ok=True)
        _get_s3_client(settings.MINIO_ENDPOINT).delete_object(Bucket=settings.MINIO_BUCKET, Key=object_key)
    except Exception as exc:
        logger.warning("Stored file %s could not be deleted: %s", object_key, exc)


def generate_presigned_download_url(object_key: str, filename: str, expires_seconds: int = 900) -> str:
    """SEC-005 / SEC-24: Generate a 15-minute (900s) AWS SigV4 presigned URL."""
    s3 = _get_s3_client(settings.MINIO_PUBLIC_ENDPOINT)
    return s3.generate_presigned_url(
        ClientMethod="get_object",
        Params={
            "Bucket": settings.MINIO_BUCKET,
            "Key": object_key,
            "ResponseContentDisposition": content_disposition(filename),
        },
        ExpiresIn=expires_seconds,
    )


def check_minio_health() -> dict[str, str | bool]:
    try:
        s3 = _get_s3_client(settings.MINIO_ENDPOINT)
        s3.list_buckets()
        return {"online": True, "bucket": settings.MINIO_BUCKET, "endpoint": settings.MINIO_ENDPOINT}
    except Exception as exc:
        return {"online": False, "bucket": settings.MINIO_BUCKET, "detail": str(exc)[:120]}
