"""Reads what ops/backup.sh reports about the backups (NFR-41, NFR-42). The backups themselves run in the pg_backup container."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from app.core.config import settings

STALE_AFTER = timedelta(minutes=60)
_started = datetime.now(timezone.utc)


def _time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def saved_backups(limit: int = 10) -> list[dict[str, Any]]:
    folder = Path(settings.BACKUP_DIR)
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("cfms_*.dump"), key=lambda p: p.name, reverse=True)[:limit]
    found = []
    for f in files:
        try:
            st = f.stat()
        except FileNotFoundError:  # cleared away while we were reading
            continue
        found.append({"filename": f.name, "size_bytes": st.st_size, "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()})
    return found


def backup_status(now: datetime | None = None) -> dict[str, Any]:
    """`online` means that a good backup was made within the last hour. `problem` says in one sentence what is wrong."""
    now = now or datetime.now(timezone.utc)
    try:
        report = json.loads((Path(settings.BACKUP_DIR) / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {}
    last = _time(report.get("last_ok_at"))
    fresh = last is not None and now - last <= STALE_AFTER
    problem = ""
    if not fresh:
        problem = report.get("error") or "No backup was made in the last hour."
    elif report.get("test_error"):
        problem = report["test_error"]
    elif report.get("copy_error"):
        problem = report["copy_error"]
    return {
        "online": fresh,
        "problem": problem,
        "last_ok_at": report.get("last_ok_at") or None,
        "copy_ok_at": report.get("copy_ok_at") or None,
        "test_ok_at": report.get("test_ok_at") or None,
        "test_orders": report.get("test_orders") or 0,
        "test_seconds": report.get("test_seconds") or 0,
        "every_minutes": report.get("every_minutes"),
        "retention_days": report.get("retention_days"),
    }


def backup_alert(now: datetime) -> str:
    """The problem staff must hear about, or nothing. A start of the system gets an hour to make its first backup."""
    if not Path(settings.BACKUP_DIR).is_dir():
        return ""
    status = backup_status(now)
    if not status["online"] and status["last_ok_at"] is None and now - _started <= STALE_AFTER:
        return ""
    return status["problem"]
