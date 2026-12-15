"""Proactive SLA breach and registration deadline alert generator."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from backend.db import parse_iso, utc_now
from backend.models import AlertItem
from backend.services.eligibility import evaluate_eligibility, row_to_drive_dict

SEVERITY_ORDER: dict[str, int] = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}


def generate_alerts(
    conn: sqlite3.Connection,
    severity: str | None = None,
    alert_type: str | None = None,
    drive_id: str | None = None,
    reference_time: datetime | None = None,
) -> list[AlertItem]:
    """Generate sorted deadline and stage SLA alerts across drives and active applications."""
    now = reference_time or utc_now()
    alerts: list[AlertItem] = []

    students = conn.execute("SELECT * FROM students").fetchall()
    drives = [row_to_drive_dict(r) for r in conn.execute("SELECT * FROM drives").fetchall()]
    app_rows = conn.execute(
        """
        SELECT
            a.*,
            s.full_name,
            d.company_name,
            d.role_title,
            d.stage_sla_days
        FROM applications a
        JOIN students s ON s.student_id = a.student_id
        JOIN drives d ON d.drive_id = a.drive_id
        """
    ).fetchall()

    registered_by_drive: dict[str, set[str]] = {}
    for app in app_rows:
        registered_by_drive.setdefault(app["drive_id"], set()).add(app["student_id"])

    # 1. Registration deadline & unregistered eligible cohort alerts
    for drive in drives:
        if drive["drive_status"] != "OPEN":
            continue
        deadline_dt = parse_iso(drive["registration_deadline"])
        hours_left = (deadline_dt - now).total_seconds() / 3600.0
        reg_students = registered_by_drive.get(drive["drive_id"], set())

        unregistered_eligible = sum(
            1
            for s in students
            if s["student_id"] not in reg_students and evaluate_eligibility(s, drive).is_eligible
        )

        if hours_left < 0:
            alerts.append(
                AlertItem(
                    alert_id=f"ALERT-EXP-{drive['drive_id']}",
                    alert_type="REGISTRATION_DEADLINE_EXPIRED",
                    severity="CRITICAL",
                    drive_id=drive["drive_id"],
                    company_name=drive["company_name"],
                    title=f"Open Drive Past Deadline: {drive['company_name']}",
                    message=(
                        f"Drive '{drive['role_title']}' is still marked OPEN but its deadline "
                        f"passed {abs(hours_left):.1f}h ago ({unregistered_eligible} eligible unregistered)."
                    ),
                    recommended_action="Close registration (set drive_status=IN_PROGRESS) and finalize OA shortlist.",
                    metric_value=round(abs(hours_left), 2),
                )
            )
        elif hours_left <= 48.0 and unregistered_eligible > 0:
            sev = "CRITICAL" if hours_left <= 24.0 else "HIGH"
            alerts.append(
                AlertItem(
                    alert_id=f"ALERT-DL-{drive['drive_id']}",
                    alert_type="REGISTRATION_DEADLINE_URGENT",
                    severity=sev,
                    drive_id=drive["drive_id"],
                    company_name=drive["company_name"],
                    title=f"{drive['company_name']} closes in {hours_left:.1f}h",
                    message=(
                        f"{unregistered_eligible} eligible student(s) have not registered yet for "
                        f"{drive['role_title']} ({drive['ctc_lpa']} LPA)."
                    ),
                    recommended_action="Send targeted reminder to eligible unregistered students immediately.",
                    metric_value=float(unregistered_eligible),
                )
            )

    # 2. Stage SLA breach and warning alerts for active applications
    for app in app_rows:
        if app["outcome"] != "ACTIVE":
            continue
        entered_dt = parse_iso(app["stage_entered_at"])
        days_stuck = max(0.0, (now - entered_dt).total_seconds() / 86400.0)
        sla_days = int(app["stage_sla_days"])

        if days_stuck > float(sla_days):
            sev = (
                "CRITICAL"
                if (days_stuck >= float(sla_days) + 3.0 or days_stuck >= 2.0 * float(sla_days))
                else "HIGH"
            )
            alerts.append(
                AlertItem(
                    alert_id=f"ALERT-SLA-{app['application_id']}",
                    alert_type="STAGE_SLA_BREACH",
                    severity=sev,
                    drive_id=app["drive_id"],
                    company_name=app["company_name"],
                    title=f"SLA Breach in {app['current_stage']}: {app['full_name']}",
                    message=(
                        f"{app['full_name']} ({app['student_id']}) has been stuck in "
                        f"{app['current_stage']} for {days_stuck:.1f} days (SLA: {sla_days}d) "
                        f"at {app['company_name']}."
                    ),
                    recommended_action=f"Follow up with {app['company_name']} panel or update stage outcome.",
                    metric_value=round(days_stuck, 2),
                    student_id=app["student_id"],
                    application_id=app["application_id"],
                    stage=app["current_stage"],
                )
            )
        elif days_stuck >= 0.75 * float(sla_days):
            alerts.append(
                AlertItem(
                    alert_id=f"ALERT-WARN-{app['application_id']}",
                    alert_type="STAGE_SLA_WARNING",
                    severity="MEDIUM",
                    drive_id=app["drive_id"],
                    company_name=app["company_name"],
                    title=f"Approaching SLA in {app['current_stage']}: {app['full_name']}",
                    message=(
                        f"{app['full_name']} has spent {days_stuck:.1f} of {sla_days} allowed days "
                        f"in {app['current_stage']} for {app['company_name']}."
                    ),
                    recommended_action="Schedule next round update before SLA breach occurs.",
                    metric_value=round(days_stuck, 2),
                    student_id=app["student_id"],
                    application_id=app["application_id"],
                    stage=app["current_stage"],
                )
            )

    if severity:
        sev_upper = severity.strip().upper()
        alerts = [a for a in alerts if a.severity == sev_upper]
    if alert_type:
        type_upper = alert_type.strip().upper()
        alerts = [a for a in alerts if a.alert_type == type_upper]
    if drive_id:
        alerts = [a for a in alerts if a.drive_id == drive_id]

    alerts.sort(
        key=lambda a: (
            SEVERITY_ORDER.get(a.severity, 99),
            -a.metric_value,
            a.alert_id,
        )
    )
    return alerts
