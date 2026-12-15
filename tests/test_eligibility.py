"""Tests for automated eligibility rule matching across students and drives."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.services.eligibility import evaluate_eligibility


def _base_student(**overrides):
    student = {
        "student_id": "STU-TEST-01",
        "full_name": "Test Student",
        "branch": "CSE",
        "graduation_year": 2026,
        "cgpa": 8.2,
        "active_backlogs": 0,
        "tenth_pct": 85.0,
        "twelfth_pct": 84.0,
        "skills": "Python,SQL",
        "placement_status": "UNPLACED",
    }
    student.update(overrides)
    return student


def _base_drive(**overrides):
    drive = {
        "drive_id": "DRV-TEST-01",
        "company_name": "TestCorp",
        "role_title": "Analyst",
        "tier": "Dream",
        "ctc_lpa": 12.0,
        "min_cgpa": 7.5,
        "max_backlogs": 0,
        "allowed_branches": ["CSE", "IT"],
        "min_tenth_pct": 75.0,
        "min_twelfth_pct": 75.0,
        "allow_already_placed": False,
        "registration_deadline": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
        "drive_status": "OPEN",
        "stage_sla_days": 5,
    }
    drive.update(overrides)
    return drive


def test_eligibility_passes_when_all_criteria_met():
    result = evaluate_eligibility(_base_student(), _base_drive())
    assert result.is_eligible is True
    assert result.failure_reasons == []


def test_eligibility_flags_multiple_failed_rules_precisely():
    student = _base_student(
        cgpa=6.9,
        active_backlogs=2,
        branch="MECH",
        tenth_pct=70.0,
        twelfth_pct=72.0,
    )
    result = evaluate_eligibility(student, _base_drive())
    assert result.is_eligible is False
    assert len(result.failure_reasons) == 5
    joined = " | ".join(result.failure_reasons)
    assert "CGPA" in joined
    assert "Active backlogs" in joined
    assert "Branch MECH" in joined
    assert "10th score" in joined
    assert "12th score" in joined


def test_eligibility_respects_placed_and_opted_out_policies():
    placed_student = _base_student(placement_status="PLACED")
    strict_drive = _base_drive(allow_already_placed=False)
    open_placed_drive = _base_drive(allow_already_placed=True)

    assert evaluate_eligibility(placed_student, strict_drive).is_eligible is False
    assert evaluate_eligibility(placed_student, open_placed_drive).is_eligible is True

    opted_out = _base_student(placement_status="OPTED_OUT")
    assert evaluate_eligibility(opted_out, open_placed_drive).is_eligible is False


def test_student_eligible_drives_endpoint_returns_reasons_and_countdown(client):
    # STU-2026-015 has CGPA 6.60, 2 backlogs, ECE -> ineligible for DRV-2026-001 (Super Dream CSE/IT/AIDS, CGPA 8.0)
    resp = client.get("/api/students/STU-2026-015/eligible-drives")
    assert resp.status_code == 200
    drives = resp.json()
    assert len(drives) >= 6

    apex = next(d for d in drives if d["drive_id"] == "DRV-2026-001")
    assert apex["is_eligible"] is False
    assert apex["can_register_now"] is False
    assert len(apex["failure_reasons"]) >= 3

    # STU-2026-019 (IT, 8.15 CGPA, 0 backlogs) has not applied to DRV-2026-001 -> eligible & can register
    resp_ok = client.get("/api/students/STU-2026-019/eligible-drives")
    assert resp_ok.status_code == 200
    apex_ok = next(d for d in resp_ok.json() if d["drive_id"] == "DRV-2026-001")
    assert apex_ok["is_eligible"] is True
    assert apex_ok["already_applied"] is False
    assert apex_ok["can_register_now"] is True
    assert apex_ok["hours_to_deadline"] > 0


def test_drive_eligible_students_endpoint_splits_cohorts(client):
    resp = client.get("/api/drives/DRV-2026-003/eligible-students")
    assert resp.status_code == 200
    data = resp.json()
    assert data["drive_id"] == "DRV-2026-003"
    assert data["eligible_count"] + data["ineligible_count"] == 20
    assert all(s["branch"] in {"ECE", "EEE"} for s in data["eligible_students"])
