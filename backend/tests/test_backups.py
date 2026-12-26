"""NFR-41 / NFR-42: the back office shows the real state of the backups and tells staff when they stop."""
from datetime import datetime, timedelta, timezone
import json

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.iam_mnu_prc import Notification
from app.services import backups
from app.services.housekeeping import check_backups

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 12, 26, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def report(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    monkeypatch.setattr(backups, "_started", NOW - timedelta(days=1))

    def write(minutes_ago: int, **extra):
        last = (NOW - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        (tmp_path / "status.json").write_text(json.dumps({"last_ok_at": last, "error": "", "copy_error": "", "test_error": "", "test_orders": 5} | extra), encoding="utf-8")

    return write


async def test_fresh_backup_is_fine(report):
    report(12)
    status = backups.backup_status(NOW)
    assert status["online"] and status["problem"] == "" and status["test_orders"] == 5


@pytest.mark.parametrize(
    "minutes, extra, problem, online",
    [
        (61, {}, "No backup was made in the last hour.", False),
        (90, {"error": "The disk is almost full."}, "The disk is almost full.", False),
        (5, {"test_error": "The practice restore failed."}, "The practice restore failed.", True),
        (5, {"copy_error": "The backup folder is not connected."}, "The backup folder is not connected.", True),
    ],
)
async def test_problems_are_named(report, minutes, extra, problem, online):
    report(minutes, **extra)
    status = backups.backup_status(NOW)
    assert (status["problem"], status["online"]) == (problem, online)


async def test_missing_or_broken_report_is_not_called_fine(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    assert not backups.backup_status(NOW)["online"]
    (tmp_path / "status.json").write_text("{half", encoding="utf-8")
    assert backups.backup_status(NOW)["problem"]


async def test_staff_are_told_once_a_day(api, report):
    async with api.sessions() as db:
        report(5)
        assert await check_backups(db, NOW) == 0
        report(120)
        assert await check_backups(db, NOW) == 1
        assert await check_backups(db, NOW + timedelta(minutes=5)) == 0
        assert await check_backups(db, NOW + timedelta(days=1)) == 1
        await db.commit()
        notes = (await db.execute(select(Notification).where(Notification.category == "system"))).scalars().all()
        assert len(notes) == 2 and {n.message for n in notes} == {"No backup was made in the last hour."}


async def test_a_new_system_gets_time_for_its_first_backup(api, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    monkeypatch.setattr(backups, "_started", NOW - timedelta(minutes=10))
    async with api.sessions() as db:
        assert await check_backups(db, NOW) == 0
        assert await check_backups(db, NOW + timedelta(hours=1)) == 1


async def test_settings_screen_shows_the_state(api, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    (tmp_path / "cfms_20261226_090000.dump").write_bytes(b"x" * 10)
    (tmp_path / "files_20261226_090000.tar.gz").write_bytes(b"x")
    data = await api.get("/system/health")
    assert [b["filename"] for b in data["backups"]] == ["cfms_20261226_090000.dump"]
    assert data["integrations"]["PG_BACKUP"]["problem"]
