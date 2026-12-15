"""Tests for funnel math conservation, stage transitions, bottleneck latency, and department analytics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.services.analytics import (
    compute_bottleneck_analytics,
    compute_department_analytics,
    compute_funnel_analytics,
)


def _assert_funnel_conserved(funnel_payload: dict) -> None:
    counts = [stage["count"] for stage in funnel_payload["stages"]]
    assert len(counts) == 6
    assert funnel_payload["conservation_verified"] is True
    for i in range(len(counts) - 1):
        assert counts[i] >= counts[i + 1] >= 0
    for stage in funnel_payload["stages"]:
        assert 0.0 <= stage["prev_stage_conv_pct"] <= 100.0
        assert 0.0 <= stage["from_eligible_pct"] <= 100.0
        assert 0.0 <= stage["from_registered_pct"] <= 100.0


def test_global_and_filtered_funnel_conservation(client):
    global_resp = client.get("/api/analytics/funnel")
    assert global_resp.status_code == 200
    global_data = global_resp.json()
    _assert_funnel_conserved(global_data)
    assert [s["stage"] for s in global_data["stages"]] == [
        "Eligible",
        "Registered",
        "OA",
        "Technical",
        "HR",
        "Offered",
    ]
    assert global_data["stages"][1]["count"] == 20
    assert global_data["stages"][5]["count"] == 4

    # Filter by specific drive and specific branch
    for drive_id in ("DRV-2026-001", "DRV-2026-002", "DRV-2026-005"):
        r = client.get(f"/api/analytics/funnel?drive_id={drive_id}")
        assert r.status_code == 200
        _assert_funnel_conserved(r.json())

    for branch in ("CSE", "IT", "ECE", "MECH", "CIVIL"):
        r = client.get(f"/api/analytics/funnel?branch={branch}")
        assert r.status_code == 200
        _assert_funnel_conserved(r.json())


def test_end_to_end_registration_and_stage_progression_updates_funnel_and_status(client):
    # Register STU-2026-019 (IT, 8.15 CGPA) for DRV-2026-001
    reg_resp = client.post(
        "/api/applications",
        json={"student_id": "STU-2026-019", "drive_id": "DRV-2026-001", "notes": "Applied via portal"},
    )
    assert reg_resp.status_code == 201
    app_data = reg_resp.json()
    app_id = app_data["application_id"]
    assert app_data["current_stage"] == "REGISTERED"
    assert app_data["outcome"] == "ACTIVE"

    # Progress through OA -> TECHNICAL -> HR -> OFFERED
    for stage in ("OA", "TECHNICAL", "HR", "OFFERED"):
        tr_resp = client.patch(
            f"/api/applications/{app_id}/stage",
            json={"to_stage": stage, "notes": f"Cleared {stage}"},
        )
        assert tr_resp.status_code == 200
        assert tr_resp.json()["current_stage"] == stage
        assert tr_resp.json()["highest_stage_reached"] == stage

    # Student should now be automatically marked PLACED
    stu_resp = client.get("/api/students/STU-2026-019")
    assert stu_resp.status_code == 200
    assert stu_resp.json()["placement_status"] == "PLACED"

    # Funnel conservation must still strictly hold after offer promotion
    funnel_resp = client.get("/api/analytics/funnel?drive_id=DRV-2026-001")
    assert funnel_resp.status_code == 200
    funnel_data = funnel_resp.json()
    _assert_funnel_conserved(funnel_data)
    assert funnel_data["stages"][5]["count"] == 2  # Original offer + STU-2026-019


def test_rejected_application_preserves_highest_stage_conservation(client):
    # APP-2026-003 is currently in TECHNICAL; reject at TECHNICAL
    rej_resp = client.patch(
        "/api/applications/APP-2026-003/stage",
        json={"to_stage": "REJECTED", "notes": "Did not clear system design"},
    )
    assert rej_resp.status_code == 200
    body = rej_resp.json()
    assert body["current_stage"] == "REJECTED"
    assert body["highest_stage_reached"] == "TECHNICAL"
    assert body["outcome"] == "REJECTED"

    funnel_resp = client.get("/api/analytics/funnel?drive_id=DRV-2026-001")
    assert funnel_resp.status_code == 200
    _assert_funnel_conserved(funnel_resp.json())


def test_bottleneck_latency_analyzer_identifies_stalled_stages(client):
    resp = client.get("/api/analytics/bottlenecks")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_active_applications"] > 0
    assert data["total_sla_breaches"] >= 1
    assert data["primary_bottleneck_stage"] in {"REGISTERED", "OA", "TECHNICAL", "HR"}
    assert len(data["by_stage"]) == 4
    assert sum(1 for s in data["by_stage"] if s["is_bottleneck"]) == 1
    assert len(data["by_drive"]) >= 1


def test_department_conversion_analytics_metrics(client):
    resp = client.get("/api/analytics/departments")
    assert resp.status_code == 200
    depts = resp.json()
    assert len(depts) == 6
    by_branch = {d["branch"]: d for d in depts}
    assert by_branch["CSE"]["offered_count"] == 2
    assert by_branch["IT"]["offered_count"] == 1
    assert by_branch["EEE"]["offered_count"] == 1
    for item in depts:
        assert 0.0 <= item["placement_rate_pct"] <= 100.0
        assert 0.0 <= item["offer_conversion_pct"] <= 100.0


def test_empty_db_analytics_return_clean_zeros(empty_conn):
    funnel = compute_funnel_analytics(empty_conn)
    assert funnel.conservation_verified is True
    assert all(s.count == 0 for s in funnel.stages)

    bottlenecks = compute_bottleneck_analytics(
        empty_conn, reference_time=datetime(2026, 12, 14, tzinfo=timezone.utc)
    )
    assert bottlenecks.primary_bottleneck_stage is None
    assert bottlenecks.total_active_applications == 0
    assert bottlenecks.total_sla_breaches == 0

    depts = compute_department_analytics(empty_conn)
    assert depts == []
