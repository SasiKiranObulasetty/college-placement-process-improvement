"""FastAPI application for College Placement Process Improvement."""

from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.db import PROJECT_ROOT, get_connection, init_db, to_iso, utc_now
from backend.models import (
    AlertItem,
    ApplicationCreate,
    ApplicationOut,
    BottleneckAnalyticsOut,
    DepartmentConversionMetric,
    DriveCreate,
    DriveOut,
    FunnelAnalyticsOut,
    StageTransitionRequest,
    StudentCreate,
    StudentDriveEligibilityItem,
    StudentOut,
)
from backend.services.alerts import generate_alerts
from backend.services.analytics import (
    compute_bottleneck_analytics,
    compute_department_analytics,
    compute_funnel_analytics,
)
from backend.services.applications import (
    list_applications,
    register_student_for_drive,
    transition_application_stage,
)
from backend.services.eligibility import (
    get_drive_eligible_students,
    get_student_eligible_drives,
    row_to_drive_dict,
)

FRONTEND_DIR: Path = PROJECT_ROOT / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema and seed sample data on startup."""
    init_db(seed=True)
    yield


app = FastAPI(
    title="College Placement Process Improvement API",
    version="1.0.0",
    description=(
        "Unified campus placement eligibility matcher, funnel analytics engine, "
        "bottleneck latency analyzer, and SLA alert platform."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, Any]:
    """Check service and SQLite database health."""
    with get_connection() as conn:
        students_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        drives_count = conn.execute("SELECT COUNT(*) FROM drives").fetchone()[0]
        applications_count = conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    return {
        "status": "ok",
        "database": "connected",
        "counts": {
            "students": students_count,
            "drives": drives_count,
            "applications": applications_count,
        },
    }


@app.get("/api/students", response_model=list[StudentOut])
def api_list_students(
    branch: str | None = Query(default=None),
    placement_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> list[StudentOut]:
    """List students with optional branch, placement status, and text search filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if branch and branch.strip():
        clauses.append("branch = ?")
        params.append(branch.strip().upper())
    if placement_status and placement_status.strip():
        clauses.append("placement_status = ?")
        params.append(placement_status.strip().upper())
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        clauses.append("(student_id LIKE ? OR full_name LIKE ? OR skills LIKE ?)")
        params.extend([pattern, pattern, pattern])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM students {where_sql} ORDER BY cgpa DESC, student_id ASC",
            params,
        ).fetchall()
    return [StudentOut(**dict(row)) for row in rows]


@app.post("/api/students", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
def api_create_student(payload: StudentCreate) -> StudentOut:
    """Create a new student academic profile."""
    now_iso = to_iso(utc_now())
    with get_connection() as conn:
        try:
            conn.execute(
                """
                INSERT INTO students (
                    student_id, full_name, branch, graduation_year, cgpa,
                    active_backlogs, tenth_pct, twelfth_pct, skills,
                    placement_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.student_id,
                    payload.full_name,
                    payload.branch,
                    payload.graduation_year,
                    payload.cgpa,
                    payload.active_backlogs,
                    payload.tenth_pct,
                    payload.twelfth_pct,
                    payload.skills,
                    payload.placement_status,
                    now_iso,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Student '{payload.student_id}' already exists",
            ) from exc

        row = conn.execute(
            "SELECT * FROM students WHERE student_id = ?", (payload.student_id,)
        ).fetchone()
    return StudentOut(**dict(row))


@app.get("/api/students/{student_id}", response_model=StudentOut)
def api_get_student(student_id: str) -> StudentOut:
    """Fetch a single student profile."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM students WHERE student_id = ?", (student_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{student_id}' not found",
        )
    return StudentOut(**dict(row))


@app.get(
    "/api/students/{student_id}/eligible-drives",
    response_model=list[StudentDriveEligibilityItem],
)
def api_student_eligible_drives(student_id: str) -> list[StudentDriveEligibilityItem]:
    """Evaluate all placement drives for a specific student."""
    with get_connection() as conn:
        items = get_student_eligible_drives(conn, student_id)
    if items is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student '{student_id}' not found",
        )
    return items


@app.get("/api/drives", response_model=list[DriveOut])
def api_list_drives(
    drive_status: str | None = Query(default=None),
    tier: str | None = Query(default=None),
) -> list[DriveOut]:
    """List placement drives with optional status and tier filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if drive_status and drive_status.strip():
        clauses.append("drive_status = ?")
        params.append(drive_status.strip().upper())
    if tier and tier.strip():
        clauses.append("tier = ?")
        params.append(tier.strip())

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM drives {where_sql} ORDER BY registration_deadline ASC",
            params,
        ).fetchall()
    return [DriveOut(**row_to_drive_dict(row)) for row in rows]


@app.post("/api/drives", response_model=DriveOut, status_code=status.HTTP_201_CREATED)
def api_create_drive(payload: DriveCreate) -> DriveOut:
    """Create a new campus placement drive."""
    now_iso = to_iso(utc_now())
    deadline_iso = to_iso(payload.registration_deadline)
    with get_connection() as conn:
        try:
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
                    payload.drive_id,
                    payload.company_name,
                    payload.role_title,
                    payload.tier,
                    payload.ctc_lpa,
                    payload.min_cgpa,
                    payload.max_backlogs,
                    json.dumps(payload.allowed_branches),
                    payload.min_tenth_pct,
                    payload.min_twelfth_pct,
                    1 if payload.allow_already_placed else 0,
                    deadline_iso,
                    payload.drive_status,
                    payload.stage_sla_days,
                    now_iso,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Drive '{payload.drive_id}' already exists",
            ) from exc

        row = conn.execute(
            "SELECT * FROM drives WHERE drive_id = ?", (payload.drive_id,)
        ).fetchone()
    return DriveOut(**row_to_drive_dict(row))


@app.get("/api/drives/{drive_id}", response_model=DriveOut)
def api_get_drive(drive_id: str) -> DriveOut:
    """Fetch a single placement drive."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM drives WHERE drive_id = ?", (drive_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Drive '{drive_id}' not found",
        )
    return DriveOut(**row_to_drive_dict(row))


@app.get("/api/drives/{drive_id}/eligible-students")
def api_drive_eligible_students(drive_id: str) -> dict[str, Any]:
    """Return eligible and ineligible student breakdown for a drive."""
    with get_connection() as conn:
        summary = get_drive_eligible_students(conn, drive_id)
    if summary is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Drive '{drive_id}' not found",
        )
    return summary


@app.get("/api/applications", response_model=list[ApplicationOut])
def api_list_applications(
    drive_id: str | None = Query(default=None),
    student_id: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
) -> list[ApplicationOut]:
    """List drive applications with live stage wait days and SLA breach flags."""
    with get_connection() as conn:
        return list_applications(
            conn,
            drive_id=drive_id,
            student_id=student_id,
            stage=stage,
            outcome=outcome,
        )


@app.post(
    "/api/applications",
    response_model=ApplicationOut,
    status_code=status.HTTP_201_CREATED,
)
def api_create_application(payload: ApplicationCreate) -> ApplicationOut:
    """Register an eligible student for an open placement drive."""
    with get_connection() as conn:
        return register_student_for_drive(
            conn,
            student_id=payload.student_id,
            drive_id=payload.drive_id,
            notes=payload.notes,
        )


@app.patch("/api/applications/{application_id}/stage", response_model=ApplicationOut)
def api_transition_application_stage(
    application_id: str,
    payload: StageTransitionRequest,
) -> ApplicationOut:
    """Advance or terminate an application's interview stage."""
    with get_connection() as conn:
        return transition_application_stage(
            conn,
            application_id=application_id,
            to_stage=payload.to_stage,
            notes=payload.notes,
        )


@app.get("/api/analytics/funnel", response_model=FunnelAnalyticsOut)
def api_funnel_analytics(
    drive_id: str | None = Query(default=None),
    branch: str | None = Query(default=None),
) -> FunnelAnalyticsOut:
    """Compute conserved placement funnel counts and stage conversion rates."""
    with get_connection() as conn:
        if drive_id:
            exists = conn.execute(
                "SELECT 1 FROM drives WHERE drive_id = ?", (drive_id,)
            ).fetchone()
            if exists is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Drive '{drive_id}' not found",
                )
        return compute_funnel_analytics(conn, drive_id=drive_id, branch=branch)


@app.get("/api/analytics/bottlenecks", response_model=BottleneckAnalyticsOut)
def api_bottleneck_analytics(
    drive_id: str | None = Query(default=None),
) -> BottleneckAnalyticsOut:
    """Compute per-stage and per-drive wait latencies and SLA breach rates."""
    with get_connection() as conn:
        if drive_id:
            exists = conn.execute(
                "SELECT 1 FROM drives WHERE drive_id = ?", (drive_id,)
            ).fetchone()
            if exists is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Drive '{drive_id}' not found",
                )
        return compute_bottleneck_analytics(conn, drive_id=drive_id)


@app.get(
    "/api/analytics/departments",
    response_model=list[DepartmentConversionMetric],
)
def api_department_analytics() -> list[DepartmentConversionMetric]:
    """Compute branch-wise conversion and placement performance."""
    with get_connection() as conn:
        return compute_department_analytics(conn)


@app.get("/api/alerts", response_model=list[AlertItem])
def api_alerts(
    severity: str | None = Query(default=None),
    alert_type: str | None = Query(default=None),
    drive_id: str | None = Query(default=None),
) -> list[AlertItem]:
    """Return prioritized SLA breach and deadline alerts."""
    with get_connection() as conn:
        return generate_alerts(
            conn,
            severity=severity,
            alert_type=alert_type,
            drive_id=drive_id,
        )


app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
