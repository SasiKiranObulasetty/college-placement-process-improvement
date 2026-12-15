"""Negative validation, HTTP error contract, and static UI smoke tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def test_health_and_frontend_root_served(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["counts"]["students"] == 20

    root = client.get("/")
    assert root.status_code == 200
    assert "Placement Process Improvement" in root.text


def test_pydantic_rejects_invalid_student_and_drive_inputs(client):
    bad_student = client.post(
        "/api/students",
        json={
            "student_id": "STU-BAD-1",
            "full_name": "Invalid CGPA",
            "branch": "CSE",
            "graduation_year": 2026,
            "cgpa": 11.5,
            "active_backlogs": -1,
            "tenth_pct": 105.0,
            "twelfth_pct": 85.0,
        },
    )
    assert bad_student.status_code == 422

    bad_drive = client.post(
        "/api/drives",
        json={
            "drive_id": "DRV-BAD-1",
            "company_name": "ZeroCTC",
            "role_title": "Intern",
            "tier": "Dream",
            "ctc_lpa": -5.0,
            "min_cgpa": 7.0,
            "max_backlogs": 0,
            "allowed_branches": [],
            "registration_deadline": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
        },
    )
    assert bad_drive.status_code == 422


def test_duplicate_student_and_missing_resources_return_409_and_404(client):
    dup_student = client.post(
        "/api/students",
        json={
            "student_id": "STU-2026-001",
            "full_name": "Duplicate ID",
            "branch": "CSE",
            "graduation_year": 2026,
            "cgpa": 8.0,
            "active_backlogs": 0,
            "tenth_pct": 80.0,
            "twelfth_pct": 80.0,
        },
    )
    assert dup_student.status_code == 409

    assert client.get("/api/students/NON-EXISTENT").status_code == 404
    assert client.get("/api/students/NON-EXISTENT/eligible-drives").status_code == 404
    assert client.get("/api/drives/NON-EXISTENT").status_code == 404
    assert client.get("/api/drives/NON-EXISTENT/eligible-students").status_code == 404
    assert client.get("/api/analytics/funnel?drive_id=NON-EXISTENT").status_code == 404
    assert client.get("/api/analytics/bottlenecks?drive_id=NON-EXISTENT").status_code == 404


def test_ineligible_duplicate_and_closed_drive_registration_blocked(client):
    # STU-2026-015 is ineligible for DRV-2026-001 -> 400 with failure_reasons
    inelig_resp = client.post(
        "/api/applications",
        json={"student_id": "STU-2026-015", "drive_id": "DRV-2026-001"},
    )
    assert inelig_resp.status_code == 400
    assert "failure_reasons" in inelig_resp.json()["detail"]

    # Duplicate registration (STU-2026-001 already applied to DRV-2026-001) -> 409
    dup_resp = client.post(
        "/api/applications",
        json={"student_id": "STU-2026-001", "drive_id": "DRV-2026-001"},
    )
    assert dup_resp.status_code == 409

    # Closed / IN_PROGRESS drive registration (DRV-2026-005 is IN_PROGRESS) -> 400
    closed_resp = client.post(
        "/api/applications",
        json={"student_id": "STU-2026-001", "drive_id": "DRV-2026-005"},
    )
    assert closed_resp.status_code == 400


def test_invalid_stage_transitions_rejected(client):
    # APP-2026-002 is currently in HR; cannot regress to OA -> 400
    regress = client.patch(
        "/api/applications/APP-2026-002/stage",
        json={"to_stage": "OA"},
    )
    assert regress.status_code == 400

    # APP-2026-004 is in OA; cannot skip TECHNICAL directly to OFFERED -> 400
    skip_stage = client.patch(
        "/api/applications/APP-2026-004/stage",
        json={"to_stage": "OFFERED"},
    )
    assert skip_stage.status_code == 400

    # APP-2026-001 is already OFFERED (terminal); cannot transition -> 400
    terminal = client.patch(
        "/api/applications/APP-2026-001/stage",
        json={"to_stage": "REJECTED"},
    )
    assert terminal.status_code == 400
