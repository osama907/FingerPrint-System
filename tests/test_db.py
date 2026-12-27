import tempfile
from datetime import datetime
from pathlib import Path

from attendance_system import db


def test_attendance_record_is_deduplicated_and_updates_daily():
    with tempfile.TemporaryDirectory() as directory:
        database = str(Path(directory) / "attendance.sqlite3")
        db.initialize(database)
        db.upsert_user(database, "1001", "Test User")

        timestamp = datetime(2026, 12, 17, 9, 0)
        assert db.record_attendance(
            database,
            "1001",
            timestamp,
            device_uid=1,
            status=0,
            punch=0,
        )
        assert not db.record_attendance(
            database,
            "1001",
            timestamp,
            device_uid=1,
            status=0,
            punch=0,
        )

        rows = db.attendance_report(database)
        assert len(rows) == 1
        assert rows[0]["check_in"] == timestamp.isoformat()


def test_active_device_is_saved():
    with tempfile.TemporaryDirectory() as directory:
        database = str(Path(directory) / "attendance.sqlite3")
        db.initialize(database)
        db.save_device(database, "K70", "192.168.100.202", 4370, 0)

        active = db.get_active_device(database)
        assert active["name"] == "K70"
        assert active["ip"] == "192.168.100.202"
        assert active["port"] == 4370

