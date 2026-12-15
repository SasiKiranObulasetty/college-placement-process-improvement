"""Application registration gate and monotonic interview stage transition service."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status

from backend.db import parse_iso, to_iso, utc_now
from backend.models import FUNNEL_STAGES, STAGE_RANK, TERMINAL_STAGES, ApplicationOut
from backend.services.eligibility import evaluate_eligibility, row_to_drive_dict


def _build_application_out(
    row: sqlite3.Row,
    reference_time: datetime | None = None,
) -> ApplicationOut:
    """Hydrate an ApplicationOut model with live stage duration & SLA breach status."""
    now = reference_time or utc_now()
    entered_dt = parse_iso(row["stage_entered_at"])
    if row["outcome"] == "ACTIVE":
        days_in_stage = max(0.0, round((now - entered_dt).total_seconds() / 86400.0, 2))
    else:
        days_in_stage = 0.0
    sla_days = int(row["stage_sla_days"])
    is_breached = row["outcome"] == "ACTIVE" and days_in_stage > float(sla_days)

    return ApplicationOut(
        application_id=row["application_id"],
        student_id=row["student_id"],
        student_name=row["full_name"],
        branch=row["branch"],
        cgpa=float(row["cgpa"]),
        drive_id=row["drive_id"],
        company_name=row["company_name"],
        role_title=row["role_title"],
        current_stage=row["current_stage"],
        highest_stage_reached=row["highest_stage_reached"],
        outcome=row["outcome"],
        registered_at=row["registered_at"],
        stage_entered_at=row["stage_entered_at"],
        updated_at=row["updated_at"],
        days_in_current_stage=days_in_stage,
        stage_sla_days=sla_days,
        is_sla_breached=is_breached,
    )


def list_applications(
    conn: sqlite3.Connection,
    drive_id: str | None = None,
    student_id: str | None = None,
    stage: str | None = None,
    outcome: str | None = None,
    reference_time: datetime | None = None,
) -> list[ApplicationOut]:
    """List applications joined with student and drive metadata."""
    clauses: list[str] = []
    params: list[Any] = []

    if drive_id:
        clauses.append("a.drive_id = ?")
        params.append(drive_id)
    if student_id:
        clauses.append("a.student_id = ?")
        params.append(student_id)
    if stage:
        clauses.append("a.current_stage = ?")
        params.append(stage.upper())
    if outcome:
        clauses.append("a.outcome = ?")
        params.append(outcome.upper())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT
            a.*,
            s.full_name,
            s.branch,
            s.cgpa,
            d.company_name,
            d.role_title,
            d.stage_sla_days
        FROM applications a
        JOIN students s ON s.student_id = a.student_id
        JOIN drives d ON d.drive_id = a.drive_id
        {where_sql}
        ORDER BY a.updated_at DESC, a.application_id ASC
        """,
        params,
    ).fetchall()

    return [_build_application_out(r, reference_time=reference_time) for r in rows]


def register_student_for_drive(
    conn: sqlite3.Connection,
    student_id: str,
    drive_id: str,
    notes: str = "",
    reference_time: datetime | None = None,
) -> ApplicationOut:
    """Register a student for a drive after enforcing existence, deadline, duplicate, and eligibility checks."""
    now = reference_time or utc_now()
    now_iso = to_iso(now)

    student = conn.execute(
        "SELECT * FROM students WHERE student_id = ?", (student_id,)
    ).fetchone()
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{student_id}' not found",
        )

    drive_row = conn.execute(
        "SELECT * FROM drives WHERE drive_id = ?", (drive_id,)
    ).fetchone()
    if drive_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Drive '{drive_id}' not found",
        )

    drive = row_to_drive_dict(drive_row)
    existing = conn.execute(
        "SELECT application_id FROM applications WHERE student_id = ? AND drive_id = ?",
        (student_id, drive_id),
    ).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student '{student_id}' is already registered for drive '{drive_id}'",
        )

    if drive["drive_status"] != "OPEN":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Drive '{drive_id}' is not open for registration (status: {drive['drive_status']})",
        )

    deadline_dt = parse_iso(drive["registration_deadline"])
    if now > deadline_dt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Registration deadline for drive '{drive_id}' has passed ({drive['registration_deadline']})",
        )

    elig = evaluate_eligibility(student, drive)
    if not elig.is_eligible:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": f"Student '{student_id}' is ineligible for drive '{drive_id}'",
                "failure_reasons": elig.failure_reasons,
            },
        )

    application_id = f"APP-{uuid.uuid4().hex[:8].upper()}"
    conn.execute(
        """
        INSERT INTO applications (
            application_id, student_id, drive_id, current_stage,
            highest_stage_reached, outcome, registered_at,
            stage_entered_at, updated_at
        ) VALUES (?, ?, ?, 'REGISTERED', 'REGISTERED', 'ACTIVE', ?, ?, ?)
        """,
        (application_id, student_id, drive_id, now_iso, now_iso, now_iso),
    )

    conn.execute(
        """
        INSERT INTO stage_transitions (
            application_id, from_stage, to_stage, entered_at,
            exited_at, duration_days, notes
        ) VALUES (?, NULL, 'REGISTERED', ?, NULL, NULL, ?)
        """,
        (application_id, now_iso, notes or "Student registered for drive"),
    )

    joined = conn.execute(
        """
        SELECT
            a.*,
            s.full_name,
            s.branch,
            s.cgpa,
            d.company_name,
            d.role_title,
            d.stage_sla_days
        FROM applications a
        JOIN students s ON s.student_id = a.student_id
        JOIN drives d ON d.drive_id = a.drive_id
        WHERE a.application_id = ?
        """,
        (application_id,),
    ).fetchone()
    return _build_application_out(joined, reference_time=now)


def transition_application_stage(
    conn: sqlite3.Connection,
    application_id: str,
    to_stage: str,
    notes: str = "",
    reference_time: datetime | None = None,
) -> ApplicationOut:
    """Advance an application forward in the funnel or move to a terminal outcome."""
    now = reference_time or utc_now()
    now_iso = to_iso(now)
    target_stage = to_stage.upper()

    app_row = conn.execute(
        "SELECT * FROM applications WHERE application_id = ?", (application_id,)
    ).fetchone()
    if app_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Application '{application_id}' not found",
        )

    current_stage = app_row["current_stage"]
    if app_row["outcome"] != "ACTIVE" or current_stage in TERMINAL_STAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Application '{application_id}' is already in terminal stage '{current_stage}'",
        )

    if target_stage == current_stage:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Application '{application_id}' is already in stage '{current_stage}'",
        )

    if target_stage in FUNNEL_STAGES:
        if STAGE_RANK[target_stage] <= STAGE_RANK[current_stage]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot regress stage from '{current_stage}' to '{target_stage}'",
            )
        # Allow step-by-step advancement only (or direct OFFERED? Let's enforce sequential OA->TECHNICAL->HR->OFFERED so funnel conservation never skips!)
        if STAGE_RANK[target_stage] != STAGE_RANK[current_stage] + 1:
            expected_next = FUNNEL_STAGES[STAGE_RANK[current_stage] + 1]
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Invalid stage jump from '{current_stage}' to '{target_stage}'. "
                    f"Next active funnel stage must be '{expected_next}' (or REJECTED/WITHDRAWN)."
                ),
            )
        new_highest = target_stage
        new_outcome = "OFFERED" if target_stage == "OFFERED" else "ACTIVE"
    elif target_stage in ("REJECTED", "WITHDRAWN"):
        new_highest = app_row["highest_stage_reached"]
        new_outcome = target_stage
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported target stage '{target_stage}'",
        )

    # Close the currently open transition row
    open_transition = conn.execute(
        """
        SELECT transition_id, entered_at
        FROM stage_transitions
        WHERE application_id = ? AND exited_at IS NULL
        ORDER BY transition_id DESC
        LIMIT 1
        """,
        (application_id,),
    ).fetchone()

    if open_transition is not None:
        entered_dt = parse_iso(open_transition["entered_at"])
        duration_days = max(0.0, round((now - entered_dt).total_seconds() / 86400.0, 2))
        conn.execute(
            """
            UPDATE stage_transitions
            SET exited_at = ?, duration_days = ?
            WHERE transition_id = ?
            """,
            (now_iso, duration_days, open_transition["transition_id"]),
        )

    exited_at_new = now_iso if new_outcome != "ACTIVE" else None
    duration_new = 0.0 if new_outcome != "ACTIVE" else None
    conn.execute(
        """
        INSERT INTO stage_transitions (
            application_id, from_stage, to_stage, entered_at,
            exited_at, duration_days, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            current_stage,
            target_stage,
            now_iso,
            exited_at_new,
            duration_new,
            notes or f"Transitioned from {current_stage} to {target_stage}",
        ),
    )

    conn.execute(
        """
        UPDATE applications
        SET current_stage = ?,
            highest_stage_reached = ?,
            outcome = ?,
            stage_entered_at = ?,
            updated_at = ?
        WHERE application_id = ?
        """,
        (target_stage, new_highest, new_outcome, now_iso, now_iso, application_id),
    )

    if new_outcome == "OFFERED":
        conn.execute(
            "UPDATE students SET placement_status = 'PLACED' WHERE student_id = ?",
            (app_row["student_id"],),
        )

    joined = conn.execute(
        """
        SELECT
            a.*,
            s.full_name,
            s.branch,
            s.cgpa,
            d.company_name,
            d.role_title,
            d.stage_sla_days
        FROM applications a
        JOIN students s ON s.student_id = a.student_id
        JOIN drives d ON d.drive_id = a.drive_id
        WHERE a.application_id = ?
        """,
        (application_id,),
    ).fetchone()
    return _build_application_out(joined, reference_time=now)
