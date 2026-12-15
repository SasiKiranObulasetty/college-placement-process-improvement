"""Automated eligibility matching service for students and placement drives."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from backend.db import parse_iso, utc_now
from backend.models import EligibilityResult, StudentDriveEligibilityItem


def row_to_drive_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert a SQLite drive row into a plain dict with parsed branch list."""
    item = dict(row)
    raw_branches = item.get("allowed_branches", "[]")
    if isinstance(raw_branches, str):
        item["allowed_branches"] = json.loads(raw_branches)
    item["allow_already_placed"] = bool(item.get("allow_already_placed", 0))
    return item


def evaluate_eligibility(
    student: dict[str, Any] | sqlite3.Row,
    drive: dict[str, Any] | sqlite3.Row,
) -> EligibilityResult:
    """Evaluate a student profile against all placement drive eligibility rules."""
    s = dict(student)
    d = dict(drive)
    if isinstance(d.get("allowed_branches"), str):
        d["allowed_branches"] = json.loads(d["allowed_branches"])
    allow_already_placed = bool(d.get("allow_already_placed", False))

    reasons: list[str] = []

    if float(s["cgpa"]) < float(d["min_cgpa"]):
        reasons.append(
            f"CGPA {float(s['cgpa']):.2f} is below minimum required {float(d['min_cgpa']):.2f}"
        )

    if int(s["active_backlogs"]) > int(d["max_backlogs"]):
        reasons.append(
            f"Active backlogs ({int(s['active_backlogs'])}) exceed max allowed ({int(d['max_backlogs'])})"
        )

    allowed_branches = [b.upper() for b in d["allowed_branches"]]
    if str(s["branch"]).upper() not in allowed_branches:
        reasons.append(
            f"Branch {str(s['branch']).upper()} not in allowed branches {allowed_branches}"
        )

    if float(s["tenth_pct"]) < float(d["min_tenth_pct"]):
        reasons.append(
            f"10th score {float(s['tenth_pct']):.1f}% is below required {float(d['min_tenth_pct']):.1f}%"
        )

    if float(s["twelfth_pct"]) < float(d["min_twelfth_pct"]):
        reasons.append(
            f"12th score {float(s['twelfth_pct']):.1f}% is below required {float(d['min_twelfth_pct']):.1f}%"
        )

    placement_status = str(s.get("placement_status", "UNPLACED")).upper()
    if placement_status == "OPTED_OUT":
        reasons.append("Student has opted out of campus placements")
    elif placement_status == "PLACED" and not allow_already_placed:
        reasons.append("Student is already placed and drive does not allow placed candidates")

    return EligibilityResult(is_eligible=len(reasons) == 0, failure_reasons=reasons)


def get_student_eligible_drives(
    conn: sqlite3.Connection,
    student_id: str,
    reference_time: datetime | None = None,
) -> list[StudentDriveEligibilityItem] | None:
    """Return every drive annotated with eligibility, failure reasons, and registration state."""
    student_row = conn.execute(
        "SELECT * FROM students WHERE student_id = ?", (student_id,)
    ).fetchone()
    if student_row is None:
        return None

    now = reference_time or utc_now()
    drive_rows = conn.execute(
        "SELECT * FROM drives ORDER BY registration_deadline ASC"
    ).fetchall()
    app_rows = conn.execute(
        "SELECT * FROM applications WHERE student_id = ?", (student_id,)
    ).fetchall()
    apps_by_drive = {row["drive_id"]: dict(row) for row in app_rows}

    results: list[StudentDriveEligibilityItem] = []
    for d_row in drive_rows:
        drive = row_to_drive_dict(d_row)
        elig = evaluate_eligibility(student_row, drive)
        app = apps_by_drive.get(drive["drive_id"])
        deadline_dt = parse_iso(drive["registration_deadline"])
        hours_to_deadline = round((deadline_dt - now).total_seconds() / 3600.0, 2)
        can_register = (
            elig.is_eligible
            and app is None
            and drive["drive_status"] == "OPEN"
            and hours_to_deadline >= 0
        )

        results.append(
            StudentDriveEligibilityItem(
                drive_id=drive["drive_id"],
                company_name=drive["company_name"],
                role_title=drive["role_title"],
                tier=drive["tier"],
                ctc_lpa=float(drive["ctc_lpa"]),
                min_cgpa=float(drive["min_cgpa"]),
                max_backlogs=int(drive["max_backlogs"]),
                allowed_branches=drive["allowed_branches"],
                min_tenth_pct=float(drive["min_tenth_pct"]),
                min_twelfth_pct=float(drive["min_twelfth_pct"]),
                allow_already_placed=bool(drive["allow_already_placed"]),
                registration_deadline=drive["registration_deadline"],
                drive_status=drive["drive_status"],
                stage_sla_days=int(drive["stage_sla_days"]),
                is_eligible=elig.is_eligible,
                failure_reasons=elig.failure_reasons,
                already_applied=app is not None,
                application_id=app["application_id"] if app else None,
                current_stage=app["current_stage"] if app else None,
                outcome=app["outcome"] if app else None,
                hours_to_deadline=hours_to_deadline,
                can_register_now=can_register,
            )
        )

    return results


def get_drive_eligible_students(
    conn: sqlite3.Connection,
    drive_id: str,
) -> dict[str, Any] | None:
    """Return eligible and ineligible student cohorts for a single placement drive."""
    drive_row = conn.execute(
        "SELECT * FROM drives WHERE drive_id = ?", (drive_id,)
    ).fetchone()
    if drive_row is None:
        return None

    drive = row_to_drive_dict(drive_row)
    students = conn.execute(
        "SELECT * FROM students ORDER BY cgpa DESC, student_id ASC"
    ).fetchall()
    app_rows = conn.execute(
        "SELECT * FROM applications WHERE drive_id = ?", (drive_id,)
    ).fetchall()
    apps_by_student = {row["student_id"]: dict(row) for row in app_rows}

    eligible_students: list[dict[str, Any]] = []
    ineligible_students: list[dict[str, Any]] = []

    for s in students:
        elig = evaluate_eligibility(s, drive)
        app = apps_by_student.get(s["student_id"])
        entry = {
            "student_id": s["student_id"],
            "full_name": s["full_name"],
            "branch": s["branch"],
            "cgpa": float(s["cgpa"]),
            "active_backlogs": int(s["active_backlogs"]),
            "placement_status": s["placement_status"],
            "already_applied": app is not None,
            "application_id": app["application_id"] if app else None,
            "current_stage": app["current_stage"] if app else None,
            "failure_reasons": elig.failure_reasons,
        }
        if elig.is_eligible:
            eligible_students.append(entry)
        else:
            ineligible_students.append(entry)

    return {
        "drive_id": drive["drive_id"],
        "company_name": drive["company_name"],
        "role_title": drive["role_title"],
        "eligible_count": len(eligible_students),
        "ineligible_count": len(ineligible_students),
        "registered_count": len(apps_by_student),
        "eligible_students": eligible_students,
        "ineligible_students": ineligible_students,
    }
