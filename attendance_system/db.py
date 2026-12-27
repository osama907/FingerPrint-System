import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def connect(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def initialize(db_path):
    connection = connect(db_path)
    try:
        connection.executescript(SCHEMA)
        connection.commit()
    finally:
        connection.close()


def save_device(db_path, name, ip, port=4370, password=0):
    now = utc_now()
    with closing(connect(db_path)) as connection:
        connection.execute(
            """
            INSERT INTO devices(name, ip, port, password, active, created_at, updated_at)
            VALUES(?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(ip, port) DO UPDATE SET
                name = excluded.name,
                password = excluded.password,
                active = 1,
                updated_at = excluded.updated_at
            """,
            (name, ip, port, password, now, now),
        )
        connection.execute("UPDATE devices SET active = 0 WHERE ip != ? OR port != ?", (ip, port))
        connection.commit()


def get_active_device(db_path):
    with closing(connect(db_path)) as connection:
        return connection.execute(
            "SELECT * FROM devices WHERE active = 1 ORDER BY id DESC LIMIT 1"
        ).fetchone()


def upsert_user(db_path, device_user_id, name, card=None, privilege=0,
                password=None, group_id=None, enabled=1, role='student'):
    now = utc_now()
    with closing(connect(db_path)) as connection:
        connection.execute(
            """
            INSERT INTO users(
                device_user_id, name, card, privilege, role, password, group_id,
                enabled, created_at, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(device_user_id) DO UPDATE SET
                name = excluded.name,
                card = excluded.card,
                privilege = excluded.privilege,
                role = excluded.role,
                password = excluded.password,
                group_id = excluded.group_id,
                enabled = excluded.enabled,
                updated_at = excluded.updated_at
            """,
            (
                str(device_user_id),
                name or f"User {device_user_id}",
                card,
                privilege,
                role,
                password,
                group_id,
                enabled,
                now,
                now,
            ),
        )
        connection.commit()


def get_user_by_device_id(db_path, device_user_id):
    with closing(connect(db_path)) as connection:
        return connection.execute(
            "SELECT * FROM users WHERE device_user_id = ?",
            (str(device_user_id),),
        ).fetchone()


def list_users(db_path, role_filter=None):
    with closing(connect(db_path)) as connection:
        if role_filter:
            return connection.execute(
                "SELECT * FROM users WHERE role = ? ORDER BY CAST(device_user_id AS INTEGER), name",
                (role_filter,),
            ).fetchall()
        return connection.execute(
            "SELECT * FROM users ORDER BY CAST(device_user_id AS INTEGER), name"
        ).fetchall()


def record_leave(db_path, user_id, date, reason=None):
    """Record a leave for a user on a specific date"""
    now = utc_now()
    with closing(connect(db_path)) as connection:
        connection.execute(
            """
            INSERT INTO leaves(user_id, date, reason, created_at, updated_at)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                reason = excluded.reason,
                updated_at = excluded.updated_at
            """,
            (user_id, date, reason, now, now),
        )
        connection.commit()


def get_leave(db_path, user_id, date):
    """Get leave record for a user on a specific date"""
    with closing(connect(db_path)) as connection:
        return connection.execute(
            "SELECT * FROM leaves WHERE user_id = ? AND date = ?",
            (user_id, date),
        ).fetchone()


def delete_leave(db_path, user_id, date):
    """Delete a leave record"""
    with closing(connect(db_path)) as connection:
        connection.execute(
            "DELETE FROM leaves WHERE user_id = ? AND date = ?",
            (user_id, date),
        )
        connection.commit()


def record_attendance(db_path, device_user_id, timestamp, device_uid=None,
                      status=None, punch=None):
    timestamp_value = timestamp.isoformat() if isinstance(timestamp, datetime) else str(timestamp)
    event_type = event_type_for(punch, status)
    raw_key = "|".join((
        str(device_user_id),
        timestamp_value,
        str(device_uid or ""),
        str(status if status is not None else ""),
        str(punch if punch is not None else ""),
    ))
    now = utc_now()

    with closing(connect(db_path)) as connection:
        user = connection.execute(
            "SELECT id FROM users WHERE device_user_id = ?",
            (str(device_user_id),),
        ).fetchone()
        if user is None:
            connection.execute(
                """
                INSERT INTO users(
                    device_user_id, name, enabled, created_at, updated_at
                )
                VALUES(?, ?, 1, ?, ?)
                """,
                (
                    str(device_user_id),
                    f"User {device_user_id}",
                    now,
                    now,
                ),
            )
            user_id = connection.execute("SELECT last_insert_rowid()").fetchone()[0]
        else:
            user_id = user["id"]

        # Check if user has leave on this date
        date_str = timestamp_value[:10]
        leave = get_leave(db_path, user_id, date_str)

        try:
            connection.execute(
                """
                INSERT INTO attendance(
                    user_id, device_uid, timestamp, status, punch,
                    event_type, raw_key, created_at
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    device_uid,
                    timestamp_value,
                    status,
                    punch,
                    event_type,
                    raw_key,
                    now,
                ),
            )
        except sqlite3.IntegrityError:
            return False

        work_date = timestamp_value[:10]
        daily = connection.execute(
            """
            SELECT check_in, check_out FROM daily_attendance
            WHERE user_id = ? AND work_date = ?
            """,
            (user_id, work_date),
        ).fetchone()
        check_in = daily["check_in"] if daily else None
        check_out = daily["check_out"] if daily else None

        if event_type == "check_in":
            check_in = min(check_in, timestamp_value) if check_in else timestamp_value
        elif event_type == "check_out":
            check_out = max(check_out, timestamp_value) if check_out else timestamp_value

        connection.execute(
            """
            INSERT INTO daily_attendance(
                user_id, work_date, check_in, check_out, status, updated_at
            )
            VALUES(?, ?, ?, ?, 'Present', ?)
            ON CONFLICT(user_id, work_date) DO UPDATE SET
                check_in = excluded.check_in,
                check_out = excluded.check_out,
                updated_at = excluded.updated_at
            """,
            (user_id, work_date, check_in, check_out, now),
        )
        connection.commit()
        return True


def event_type_for(punch, status):
    if punch in (0, 4):
        return "check_in"
    if punch in (1, 5):
        return "check_out"
    if punch == 2:
        return "break_out"
    if punch == 3:
        return "break_in"
    return "check_out" if status == 1 else "check_in"


def dashboard_stats(db_path):
    today = datetime.now().date().isoformat()
    with closing(connect(db_path)) as connection:
        users = connection.execute("SELECT COUNT(*) AS count FROM users").fetchone()["count"]
        today_present = connection.execute(
            "SELECT COUNT(*) AS count FROM daily_attendance WHERE work_date = ?",
            (today,),
        ).fetchone()["count"]
        today_logs = connection.execute(
            "SELECT COUNT(*) AS count FROM attendance WHERE timestamp LIKE ?",
            (f"{today}%",),
        ).fetchone()["count"]
        month = today[:7]
        month_present = connection.execute(
            """
            SELECT COUNT(*) AS count FROM (
                SELECT user_id, work_date
                FROM daily_attendance
                WHERE work_date LIKE ?
                GROUP BY user_id, work_date
            )
            """,
            (f"{month}%",),
        ).fetchone()["count"]
        return {
            "users": users,
            "today_present": today_present,
            "today_logs": today_logs,
            "month_present": month_present,
        }


def attendance_report(db_path, start_date=None, end_date=None, user_id=None, role_filter=None):
    sql = """
        SELECT d.*, u.device_user_id, u.name, u.role
        FROM daily_attendance d
        JOIN users u ON u.id = d.user_id
        WHERE 1 = 1
    """
    params = []
    if start_date:
        sql += " AND d.work_date >= ?"
        params.append(start_date)
    if end_date:
        sql += " AND d.work_date <= ?"
        params.append(end_date)
    if user_id:
        sql += " AND d.user_id = ?"
        params.append(user_id)
    if role_filter:
        sql += " AND u.role = ?"
        params.append(role_filter)
    sql += " ORDER BY d.work_date DESC, u.name"
    with closing(connect(db_path)) as connection:
        return connection.execute(sql, params).fetchall()


def attendance_logs(db_path, limit=100, role_filter=None):
    with closing(connect(db_path)) as connection:
        sql = """
            SELECT a.*, u.device_user_id, u.name, u.role
            FROM attendance a
            JOIN users u ON u.id = a.user_id
            WHERE 1 = 1
        """
        params = []
        if role_filter:
            sql += " AND u.role = ?"
            params.append(role_filter)
        sql += " ORDER BY a.timestamp DESC"
        sql += " LIMIT ?"
        params.append(limit)
        return connection.execute(sql, params).fetchall()


def get_user_status_on_date(db_path, user_id, date):
    """
    Get the status of a user on a specific date.
    Returns 'Present' if there's check-in/check-out,
    'Leave' if leave is marked, 'Absent' otherwise.
    """
    with closing(connect(db_path)) as connection:
        # Check for leave first
        leave = get_leave(db_path, user_id, date)
        if leave:
            return "Leave", leave

        # Check for attendance records
        attendance = connection.execute(
            """
            SELECT * FROM attendance
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        if attendance:
            # Has check-in or check-out, so Present
            return "Present", None

        # No check-in/check-out and no leave = Absent
        return "Absent", None


SCHEMA = """CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_user_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    card TEXT,
    privilege INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL DEFAULT 'student',
    password TEXT,
    group_id TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    device_uid INTEGER,
    timestamp TEXT NOT NULL,
    status INTEGER,
    punch INTEGER,
    event_type TEXT NOT NULL,
    raw_key TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS daily_attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    work_date TEXT NOT NULL,
    check_in TEXT,
    check_out TEXT,
    status TEXT NOT NULL DEFAULT 'Present',
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, work_date),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS leaves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    date TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, date),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    ip TEXT NOT NULL,
    port INTEGER NOT NULL DEFAULT 4370,
    password INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(ip, port)
);

CREATE INDEX IF NOT EXISTS idx_attendance_timestamp
    ON attendance(timestamp);
CREATE INDEX IF NOT EXISTS idx_daily_work_date
    ON daily_attendance(work_date);
"""