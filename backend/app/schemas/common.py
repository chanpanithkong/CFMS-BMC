from datetime import date, datetime
from decimal import Decimal
from typing import Any
import uuid
from fastapi.encoders import jsonable_encoder
from sqlalchemy.inspection import inspect


def ok(data: Any = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": True, "data": jsonable_encoder(data)}
    if meta is not None:
        payload["meta"] = jsonable_encoder(meta)
    return payload


def page_response(
    items: list[Any],
    total: int,
    page: int,
    page_size: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    encoded_items = jsonable_encoder(items)
    total_pages = max(1, (total + page_size - 1) // page_size) if page_size > 0 else 1
    res: dict[str, Any] = {
        "ok": True,
        "items": encoded_items,
        "data": encoded_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "meta": {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        },
    }
    if extra:
        res.update(jsonable_encoder(extra))
    return res


def serialize_model(obj: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    if obj is None:
        return {}
    if isinstance(obj, dict):
        return jsonable_encoder(obj)
    excl = (exclude or set()) | {"password_hash", "totp_secret", "refresh_token_hash"}
    mapper = inspect(obj.__class__)
    out: dict[str, Any] = {}
    for col in mapper.columns:
        key = col.key
        if key in excl:
            continue
        val = getattr(obj, key)
        if isinstance(val, Decimal):
            # Keep clean string/float-compatible decimal representation without binary drift
            norm = val.normalize()
            out[key] = float(val)
            out[f"{key}_str"] = format(val, "f")
        elif isinstance(val, (uuid.UUID, datetime, date)):
            out[key] = val.isoformat() if isinstance(val, (datetime, date)) else str(val)
        else:
            out[key] = val
    return out
