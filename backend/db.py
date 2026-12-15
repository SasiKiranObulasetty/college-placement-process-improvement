"""SQLite database initialization, connection handling, and idempotent seeding."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "placement.db"
SEED_FILE_PATH = PROJECT_ROOT / "data" / "placement_seed.json"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    branch TEXT NOT NULL,
    graduation_year INTEGER NOT NULL,
    cgpa REAL NOT NULL CHECK (cgpa >= 0.0 AND cgpa <= 10.0),
    active_backlogs INTEGER NOT NULL CHECK (active_backlogs >= 0),
    tenth_pct REAL NOT NULL CHECK (tenth_pct >= 0.0 AND tenth_pct <= 100.0),
    twelfth_pct REAL NOT NULL CHECK (twelfth_pct >= 0.0 AND twelfth_pct <= 100.0),
    skills TEXT NOT NULL DEFAULT '',
    placement_status TEXT NOT NULL DEFAULT 'UNPLACED'
        CHECK (placement_status IN ('UNPLACED', 'PLACED', 'OPTED_OUT')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drives (
    drive_id TEXT PRIMARY KEY,
    company_name TEXT NOT NULL,
    role_title TEXT NOT NULL,
    tier TEXT NOT NULL CHECK (tier IN ('Super Dream', 'Dream', 'Core', 'Mass')),
    ctc_lpa REAL NOT NULL CHECK (ctc_lpa > 0.0),
    min_cgpa REAL NOT NULL CHECK (min_cgpa >= 0.0 AND min_cgpa <= 10.0),
    max_backlogs INTEGER NOT NULL CHECK (max_backlogs >= 0),
    allowed_branches TEXT NOT NULL,
    min_tenth_pct REAL NOT NULL CHECK (min_tenth_pct >= 0.0 AND min_tenth_pct <= 100.0),
    min_twelfth_pct REAL NOT NULL CHECK (min_twelfth_pct >= 0.0 AND min_twelfth_pct <= 100.0),
    allow_already_placed INTEGER NOT NULL DEFAULT 0 CHECK (allow_already_placed IN (0, 1)),
    registration_deadline TEXT NOT NULL,
    drive_status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (drive_status IN ('OPEN', 'IN_PROGRESS', 'COMPLETED', 'CANCELLED')),
    stage_sla_days INTEGER NOT NULL DEFAULT 5 CHECK (stage_sla_days >= 1),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    application_id TEXT PRIMARY KEY,
    student_id TEXT NOT NULL,
    drive_id TEXT NOT NULL,
    current_stage TEXT NOT NULL
        CHECK (current_stage IN ('REGISTERED', 'OA', 'TECHNICAL', 'HR', 'OFFERED', 'REJECTED', 'WITHDRAWN')),
    highest_stage_reached TEXT NOT NULL
        CHECK (highest_stage_reached IN ('REGISTERED', 'OA', 'TECHNICAL', 'HR', 'OFFERED')),
    outcome TEXT NOT NULL
        CHECK (outcome IN ('ACTIVE', 'OFFERED', 'REJECTED', 'WITHDRAWN')),
    registered_at TEXT NOT NULL,
    stage_entered_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (student_id, drive_id),
    FOREIGN KEY (student_id) REFERENCES students (student_id) ON DELETE CASCADE,
    FOREIGN KEY (drive_id) REFERENCES drives (drive_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stage_transitions (
    transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    from_stage TEXT,
    to_stage TEXT NOT NULL,
    entered_at TEXT NOT NULL,
    exited_at TEXT,
    duration_days REAL,
    notes TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (application_id) REFERENCES applications (application_id) ON DELETE CASCADE
);
"""


def get_db_path() -> Path:
    """Resolve active SQLite database path from environment or default location."""
    env_path = os.getenv("PLACEMENT_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    """Format a datetime as ISO-8601 UTC string."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def parse_iso(value: str) -> datetime:
    """Parse ISO-8601 timestamp into timezone-aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys and Row factory enabled."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a committed/rolled-back SQLite connection."""
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Initialize SQLite schema and optionally populate seed data if empty."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        if seed:
            seed_if_empty(conn)


def seed_if_empty(
    conn: sqlite3.Connection,
    seed_path: Path = SEED_FILE_PATH,
    reference_time: datetime | None = None,
) -> bool:
    """Populate synthetic placement data when students and drives tables are empty."""
    student_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    drive_count = conn.execute("SELECT COUNT(*) FROM drives").fetchone()[0]
    if student_count > 0 or drive_count > 0:
        return False

    if not seed_path.exists():
        return False

    payload = json.loads(seed_path.read_text(encoding="utf-8"))
    now = reference_time or utc_now()
    now_iso = to_iso(now)

    for s in payload.get("students", []):
        conn.execute(
            """
            INSERT INTO students (
                student_id, full_name, branch, graduation_year, cgpa,
                active_backlogs, tenth_pct, twelfth_pct, skills, placement_status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                s["student_id"],
                s["full_name"],
                s["branch"].upper(),
                int(s["graduation_year"]),
                float(s["cgpa"]),
                int(s["active_backlogs"]),
                float(s["tenth_pct"]),
                float(s["twelfth_pct"]),
                s.get("skills", ""),
                s.get("placement_status", "UNPLACED"),
                now_iso,
            ),
        )

    for d in payload.get("drives", []):
        if "registration_deadline" in d:
            deadline_iso = to_iso(parse_iso(d["registration_deadline"]))
        else:
            offset_hours = float(d.get("deadline_offset_hours", 48))
            deadline_iso = to_iso(now + timedelta(hours=offset_hours))

        conn.execute(
            """
            INSERT INTO drives (
                drive_id, company_name, role_title, tier, ctc_lpa, min_cgpa,
                max_backlogs, allowed_branches, min_tenth_pct, min_twelfth_pct,
                allow_already_placed, registration_deadline, drive_status,
                stage_sla_days, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                d["drive_id"],
                d["company_name"],
                d["role_title"],
                d["tier"],
                float(d["ctc_lpa"]),
                float(d["min_cgpa"]),
                int(d["max_backlogs"]),
                json.dumps([b.upper() for b in d["allowed_branches"]]),
                float(d["min_tenth_pct"]),
                float(d["min_twelfth_pct"]),
                1 if d.get("allow_already_placed", False) else 0,
                deadline_iso,
                d.get("drive_status", "OPEN"),
                int(d.get("stage_sla_days", 5)),
                now_iso,
            ),
        )

    funnel_order = ("REGISTERED", "OA", "TECHNICAL", "HR", "OFFERED")
    for app_item in payload.get("applications", []):
        history = app_item["stage_history"]
        if not history:
            continue

        registered_ts = now - timedelta(days=float(history[0]["days_ago_entered"]))
        current_stage = history[-1]["stage"]
        stage_entered_ts = now - timedelta(days=float(history[-1]["days_ago_entered"]))

        highest_stage = "REGISTERED"
        for step in history:
            if step["stage"] in funnel_order:
                if funnel_order.index(step["stage"]) > funnel_order.index(highest_stage):
                    highest_stage = step["stage"]

        if current_stage in ("OFFERED", "REJECTED", "WITHDRAWN"):
            outcome = current_stage
        else:
            outcome = "ACTIVE"

        conn.execute(
            """
            INSERT INTO applications (
                application_id, student_id, drive_id, current_stage,
                highest_stage_reached, outcome, registered_at,
                stage_entered_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                app_item["application_id"],
                app_item["student_id"],
                app_item["drive_id"],
                current_stage,
                highest_stage,
                outcome,
                to_iso(registered_ts),
                to_iso(stage_entered_ts),
                to_iso(stage_entered_ts),
            ),
        )

        for idx, step in enumerate(history):
            from_stage = history[idx - 1]["stage"] if idx > 0 else None
            entered_dt = now - timedelta(days=float(step["days_ago_entered"]))
            if idx + 1 < len(history):
                exited_dt = now - timedelta(days=float(history[idx + 1]["days_ago_entered"]))
                duration_days = round((exited_dt - entered_dt).total_seconds() / 86400.0, 2)
                exited_iso = to_iso(exited_dt)
            else:
                exited_iso = None
                duration_days = None

            conn.execute(
                """
                INSERT INTO stage_transitions (
                    application_id, from_stage, to_stage, entered_at,
                    exited_at, duration_days, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_item["application_id"],
                    from_stage,
                    step["stage"],
                    to_iso(entered_dt),
                    exited_iso,
                    duration_days,
                    "Seeded placement progression",
                ),
            )

        if outcome == "OFFERED":
            conn.execute(
                "UPDATE students SET placement_status = 'PLACED' WHERE student_id = ?",
                (app_item["student_id"],),
            )

    return True
