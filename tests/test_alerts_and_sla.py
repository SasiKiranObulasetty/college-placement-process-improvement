"""Tests for deterministic SLA breach and registration deadline alert generation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from backend.services.alerts import generate_alerts


def test_seeded_alerts_surface_deadline_and_sla_breaches(client):
    resp = client.get("/api/alerts")
    assert resp.status_code == 200
    alerts = resp.json()
    assert len(alerts) >= 4

    types = {a["alert_type"] for a in alerts}
    assert "REGISTRATION_DEADLINE_URGENT" in types
    assert "STAGE_SLA_BREACH" in types

    # Ensure severity ordering: CRITICAL -> HIGH -> MEDIUM
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    severities = [order[a["severity"]] for a in alerts]
    assert severities == sorted(severities)

    # Filter by CRITICAL severity
    crit_resp = client.get("/api/alerts?severity=CRITICAL")
    assert crit_resp.status_code == 200
    crit_alerts = crit_resp.json()
    assert len(crit_alerts) >= 1
    assert all(a["severity"] == "CRITICAL" for a in crit_alerts)


def test_alert_engine_generates_all_four_alert_categories_deterministically(empty_conn):
    ref_now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    now_iso = ref_now.isoformat()

    # Insert 2 eligible CSE students
    for sid, name in [("STU-A1", "Student One"), ("STU-A2", "Student Two")]:
        empty_conn.execute(
            """
            INSERT INTO students (
                student_id, full_name, branch, graduation_year, cgpa,
                active_backlogs, tenth_pct, twelfth_pct, skills, placement_status, created_at
            ) VALUES (?, ?, 'CSE', 2026, 8.5, 0, 88.0, 86.0, 'Python', 'UNPLACED', ?)
            """,
            (sid, name, now_iso),
        )

    # Drive 1: Open & deadline expired 5h ago -> REGISTRATION_DEADLINE_EXPIRED (CRITICAL)
    # Drive 2: Open & deadline in 12h with unregistered eligible students -> REGISTRATION_DEADLINE_URGENT (CRITICAL)
    drives = [
        ("DRV-EXP", "ExpiredCorp", "SDE", (ref_now - timedelta(hours=5)).isoformat(), 4),
        ("DRV-URG", "UrgentCorp", "Analyst", (ref_now + timedelta(hours=12)).isoformat(), 4),
    ]
    for did, comp, role, dl, sla in drives:
        empty_conn.execute(
            """
            INSERT INTO drives (
                drive_id, company_name, role_title, tier, ctc_lpa, min_cgpa,
                max_backlogs, allowed_branches, min_tenth_pct, min_twelfth_pct,
                allow_already_placed, registration_deadline, drive_status,
                stage_sla_days, created_at
            ) VALUES (?, ?, ?, 'Dream', 12.0, 7.5, 0, ?, 70.0, 70.0, 0, ?, 'OPEN', ?, ?)
            """,
            (did, comp, role, json.dumps(["CSE"]), dl, sla, now_iso),
        )

    # Application 1: stuck 7 days in OA (SLA=4 -> breach CRITICAL)
    # Application 2: stuck 3.2 days in TECHNICAL (SLA=4 -> 80% -> STAGE_SLA_WARNING MEDIUM)
    apps = [
        ("APP-BR", "STU-A1", "DRV-URG", "OA", (ref_now - timedelta(days=7)).isoformat()),
        ("APP-WN", "STU-A2", "DRV-EXP", "TECHNICAL", (ref_now - timedelta(days=3, hours=5)).isoformat()),
    ]
    for aid, sid, did, stage, entered in apps:
        empty_conn.execute(
            """
            INSERT INTO applications (
                application_id, student_id, drive_id, current_stage,
                highest_stage_reached, outcome, registered_at,
                stage_entered_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?)
            """,
            (aid, sid, did, stage, stage, entered, entered, entered),
        )

    alerts = generate_alerts(empty_conn, reference_time=ref_now)
    by_type = {a.alert_type: a for a in alerts}

    assert "REGISTRATION_DEADLINE_EXPIRED" in by_type
    assert by_type["REGISTRATION_DEADLINE_EXPIRED"].severity == "CRITICAL"

    assert "REGISTRATION_DEADLINE_URGENT" in by_type
    assert by_type["REGISTRATION_DEADLINE_URGENT"].severity == "CRITICAL"
    assert by_type["REGISTRATION_DEADLINE_URGENT"].metric_value == 1.0  # STU-A2 unregistered

    assert "STAGE_SLA_BREACH" in by_type
    assert by_type["STAGE_SLA_BREACH"].severity == "CRITICAL"
    assert by_type["STAGE_SLA_BREACH"].application_id == "APP-BR"

    assert "STAGE_SLA_WARNING" in by_type
    assert by_type["STAGE_SLA_WARNING"].severity == "MEDIUM"
    assert by_type["STAGE_SLA_WARNING"].application_id == "APP-WN"
