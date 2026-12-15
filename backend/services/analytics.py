"""Analytics engines (Funnel, Bottleneck Latency, Department Conversion) powered by pandas."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pandas as pd

from backend.db import parse_iso, utc_now
from backend.models import (
    FUNNEL_STAGES,
    STAGE_RANK,
    BottleneckAnalyticsOut,
    DepartmentConversionMetric,
    DriveBottleneckMetric,
    FunnelAnalyticsOut,
    FunnelStageMetric,
    StageBottleneckMetric,
)
from backend.services.eligibility import evaluate_eligibility, row_to_drive_dict

STAGE_LABELS: dict[str, str] = {
    "ELIGIBLE": "Eligible",
    "REGISTERED": "Registered",
    "OA": "OA",
    "TECHNICAL": "Technical",
    "HR": "HR",
    "OFFERED": "Offered",
}
ACTIVE_PIPELINE_STAGES: tuple[str, ...] = ("REGISTERED", "OA", "TECHNICAL", "HR")


def _safe_pct(numerator: float, denominator: float) -> float:
    """Compute percentage safely rounded to 2 decimals without zero-division errors."""
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 2)


def compute_funnel_analytics(
    conn: sqlite3.Connection,
    drive_id: str | None = None,
    branch: str | None = None,
) -> FunnelAnalyticsOut:
    """Compute conserved placement funnel counts and conversion rates across 6 stages."""
    branch_filter = branch.strip().upper() if branch and branch.strip() else None

    student_sql = "SELECT * FROM students"
    student_params: list[str] = []
    if branch_filter:
        student_sql += " WHERE branch = ?"
        student_params.append(branch_filter)
    students = [dict(r) for r in conn.execute(student_sql, student_params).fetchall()]

    drive_sql = "SELECT * FROM drives"
    drive_params: list[str] = []
    if drive_id:
        drive_sql += " WHERE drive_id = ?"
        drive_params.append(drive_id)
    drives = [row_to_drive_dict(r) for r in conn.execute(drive_sql, drive_params).fetchall()]

    app_clauses: list[str] = []
    app_params: list[str] = []
    if drive_id:
        app_clauses.append("a.drive_id = ?")
        app_params.append(drive_id)
    if branch_filter:
        app_clauses.append("s.branch = ?")
        app_params.append(branch_filter)
    where_apps = f"WHERE {' AND '.join(app_clauses)}" if app_clauses else ""

    apps = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT a.application_id, a.student_id, a.drive_id, a.highest_stage_reached
            FROM applications a
            JOIN students s ON s.student_id = a.student_id
            {where_apps}
            """,
            app_params,
        ).fetchall()
    ]

    registered_pairs = {(a["student_id"], a["drive_id"]) for a in apps}
    eligible_pairs: set[tuple[str, str]] = set(registered_pairs)
    for student in students:
        for drive in drives:
            if evaluate_eligibility(student, drive).is_eligible:
                eligible_pairs.add((student["student_id"], drive["drive_id"]))

    eligible_count = len(eligible_pairs)

    if apps:
        apps_df = pd.DataFrame(apps)
        apps_df["stage_rank"] = apps_df["highest_stage_reached"].map(STAGE_RANK)
        stage_counts = {
            stage: int((apps_df["stage_rank"] >= STAGE_RANK[stage]).sum())
            for stage in FUNNEL_STAGES
        }
    else:
        stage_counts = {stage: 0 for stage in FUNNEL_STAGES}

    ordered_counts: list[tuple[str, int]] = [
        ("ELIGIBLE", eligible_count),
        ("REGISTERED", stage_counts["REGISTERED"]),
        ("OA", stage_counts["OA"]),
        ("TECHNICAL", stage_counts["TECHNICAL"]),
        ("HR", stage_counts["HR"]),
        ("OFFERED", stage_counts["OFFERED"]),
    ]

    registered_total = stage_counts["REGISTERED"]
    metrics: list[FunnelStageMetric] = []
    for idx, (stage_key, count) in enumerate(ordered_counts):
        prev_count = count if idx == 0 else ordered_counts[idx - 1][1]
        next_count = ordered_counts[idx + 1][1] if idx + 1 < len(ordered_counts) else count
        drop_off = max(0, count - next_count) if idx + 1 < len(ordered_counts) else 0

        metrics.append(
            FunnelStageMetric(
                stage=STAGE_LABELS[stage_key],
                count=count,
                prev_stage_conv_pct=100.0 if idx == 0 and count > 0 else _safe_pct(count, prev_count),
                from_eligible_pct=_safe_pct(count, eligible_count),
                from_registered_pct=_safe_pct(count, registered_total) if idx >= 1 else 100.0 if eligible_count > 0 else 0.0,
                drop_off_to_next=drop_off,
            )
        )

    counts_only = [c for _, c in ordered_counts]
    conserved = all(counts_only[i] >= counts_only[i + 1] for i in range(len(counts_only) - 1)) and all(
        c >= 0 for c in counts_only
    )

    return FunnelAnalyticsOut(
        drive_id=drive_id,
        branch=branch_filter,
        stages=metrics,
        overall_eligible_to_offer_pct=_safe_pct(stage_counts["OFFERED"], eligible_count),
        registered_to_offer_pct=_safe_pct(stage_counts["OFFERED"], registered_total),
        conservation_verified=conserved,
    )


def compute_bottleneck_analytics(
    conn: sqlite3.Connection,
    drive_id: str | None = None,
    reference_time: datetime | None = None,
) -> BottleneckAnalyticsOut:
    """Analyze days stuck in active interview stages and historical transition latencies using pandas."""
    now = reference_time or utc_now()

    app_where = "WHERE a.outcome = 'ACTIVE'"
    params: list[str] = []
    if drive_id:
        app_where += " AND a.drive_id = ?"
        params.append(drive_id)

    active_rows = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT
                a.application_id,
                a.drive_id,
                a.current_stage,
                a.stage_entered_at,
                d.company_name,
                d.role_title,
                d.stage_sla_days
            FROM applications a
            JOIN drives d ON d.drive_id = a.drive_id
            {app_where}
            """,
            params,
        ).fetchall()
    ]

    trans_where = "WHERE t.exited_at IS NOT NULL AND t.from_stage IS NOT NULL"
    trans_params: list[str] = []
    if drive_id:
        trans_where += " AND a.drive_id = ?"
        trans_params.append(drive_id)

    completed_rows = [
        dict(r)
        for r in conn.execute(
            f"""
            SELECT
                t.from_stage AS stage,
                t.duration_days,
                a.drive_id
            FROM stage_transitions t
            JOIN applications a ON a.application_id = t.application_id
            {trans_where}
            """,
            trans_params,
        ).fetchall()
    ]

    # Wait durations for active applications
    active_records: list[dict] = []
    for row in active_rows:
        entered_dt = parse_iso(row["stage_entered_at"])
        wait_days = max(0.0, (now - entered_dt).total_seconds() / 86400.0)
        active_records.append(
            {
                "application_id": row["application_id"],
                "drive_id": row["drive_id"],
                "company_name": row["company_name"],
                "role_title": row["role_title"],
                "stage": row["current_stage"],
                "wait_days": round(wait_days, 2),
                "stage_sla_days": int(row["stage_sla_days"]),
                "is_breach": wait_days > float(row["stage_sla_days"]),
            }
        )

    active_df = (
        pd.DataFrame(active_records)
        if active_records
        else pd.DataFrame(
            columns=[
                "application_id",
                "drive_id",
                "company_name",
                "role_title",
                "stage",
                "wait_days",
                "stage_sla_days",
                "is_breach",
            ]
        )
    )

    completed_records = [
        {"stage": r["stage"], "wait_days": float(r["duration_days"] or 0.0)}
        for r in completed_rows
        if r["stage"] in ACTIVE_PIPELINE_STAGES
    ]
    completed_df = (
        pd.DataFrame(completed_records)
        if completed_records
        else pd.DataFrame(columns=["stage", "wait_days"])
    )

    stage_metrics_raw: list[dict] = []
    for stage in ACTIVE_PIPELINE_STAGES:
        act_sub = active_df[active_df["stage"] == stage]
        comp_sub = completed_df[completed_df["stage"] == stage]
        combined_waits = pd.concat(
            [act_sub["wait_days"], comp_sub["wait_days"]], ignore_index=True
        )

        active_count = int(len(act_sub))
        completed_count = int(len(comp_sub))
        breach_count = int(act_sub["is_breach"].sum()) if active_count > 0 else 0

        if len(combined_waits) > 0:
            avg_wait = round(float(combined_waits.mean()), 2)
            median_wait = round(float(combined_waits.median()), 2)
            p90_wait = round(float(combined_waits.quantile(0.9)), 2)
            max_wait = round(float(combined_waits.max()), 2)
        else:
            avg_wait = median_wait = p90_wait = max_wait = 0.0

        stage_metrics_raw.append(
            {
                "stage": stage,
                "active_count": active_count,
                "completed_count": completed_count,
                "avg_wait_days": avg_wait,
                "median_wait_days": median_wait,
                "p90_wait_days": p90_wait,
                "max_wait_days": max_wait,
                "sla_breach_count": breach_count,
                "sla_breach_pct": _safe_pct(breach_count, active_count),
            }
        )

    # Identify primary bottleneck stage: prioritize active SLA breaches, then avg wait days
    candidates = [m for m in stage_metrics_raw if (m["active_count"] + m["completed_count"]) > 0]
    primary_stage: str | None = None
    if candidates:
        worst = max(
            candidates,
            key=lambda m: (m["sla_breach_count"], m["avg_wait_days"], m["active_count"]),
        )
        if worst["sla_breach_count"] > 0 or worst["avg_wait_days"] > 0:
            primary_stage = worst["stage"]

    by_stage = [
        StageBottleneckMetric(**m, is_bottleneck=(m["stage"] == primary_stage))
        for m in stage_metrics_raw
    ]

    # Per-drive active bottleneck metrics
    by_drive: list[DriveBottleneckMetric] = []
    if not active_df.empty:
        grouped = active_df.groupby(
            ["drive_id", "company_name", "role_title", "stage_sla_days"], as_index=False
        )
        for (d_id, comp, role, sla), grp in grouped:
            worst_row = grp.sort_values("wait_days", ascending=False).iloc[0]
            by_drive.append(
                DriveBottleneckMetric(
                    drive_id=str(d_id),
                    company_name=str(comp),
                    role_title=str(role),
                    stage_sla_days=int(sla),
                    active_applications=int(len(grp)),
                    sla_breach_count=int(grp["is_breach"].sum()),
                    avg_active_wait_days=round(float(grp["wait_days"].mean()), 2),
                    max_active_wait_days=round(float(grp["wait_days"].max()), 2),
                    worst_stage=str(worst_row["stage"]),
                )
            )
        by_drive.sort(key=lambda item: (item.sla_breach_count, item.avg_active_wait_days), reverse=True)

    total_active = int(len(active_df))
    total_breaches = int(active_df["is_breach"].sum()) if total_active > 0 else 0
    overall_avg = round(float(active_df["wait_days"].mean()), 2) if total_active > 0 else 0.0

    return BottleneckAnalyticsOut(
        primary_bottleneck_stage=primary_stage,
        total_active_applications=total_active,
        total_sla_breaches=total_breaches,
        overall_avg_wait_days=overall_avg,
        by_stage=by_stage,
        by_drive=by_drive,
    )


def compute_department_analytics(
    conn: sqlite3.Connection,
) -> list[DepartmentConversionMetric]:
    """Compute branch-level eligibility, funnel conversions, placement rate, and avg CTC."""
    students = [dict(r) for r in conn.execute("SELECT * FROM students").fetchall()]
    if not students:
        return []

    drives = [row_to_drive_dict(r) for r in conn.execute("SELECT * FROM drives").fetchall()]
    apps = [
        dict(r)
        for r in conn.execute(
            """
            SELECT
                a.student_id,
                a.drive_id,
                a.highest_stage_reached,
                s.branch,
                d.ctc_lpa
            FROM applications a
            JOIN students s ON s.student_id = a.student_id
            JOIN drives d ON d.drive_id = a.drive_id
            """
        ).fetchall()
    ]

    students_df = pd.DataFrame(students)
    apps_df = (
        pd.DataFrame(apps)
        if apps
        else pd.DataFrame(
            columns=["student_id", "drive_id", "highest_stage_reached", "branch", "ctc_lpa"]
        )
    )
    if not apps_df.empty:
        apps_df["stage_rank"] = apps_df["highest_stage_reached"].map(STAGE_RANK)

    registered_pairs = {(a["student_id"], a["drive_id"]) for a in apps}
    eligible_by_branch: dict[str, int] = {}
    for student in students:
        b = str(student["branch"]).upper()
        for drive in drives:
            if (student["student_id"], drive["drive_id"]) in registered_pairs or evaluate_eligibility(
                student, drive
            ).is_eligible:
                eligible_by_branch[b] = eligible_by_branch.get(b, 0) + 1

    results: list[DepartmentConversionMetric] = []
    for branch, s_grp in students_df.groupby("branch"):
        branch_str = str(branch)
        total_students = int(len(s_grp))
        placed_students = int((s_grp["placement_status"] == "PLACED").sum())
        opted_out_students = int((s_grp["placement_status"] == "OPTED_OUT").sum())
        eligible_opps = eligible_by_branch.get(branch_str, 0)

        if not apps_df.empty:
            a_grp = apps_df[apps_df["branch"] == branch_str]
        else:
            a_grp = apps_df

        reg_count = int(len(a_grp))
        oa_count = int((a_grp["stage_rank"] >= STAGE_RANK["OA"]).sum()) if reg_count else 0
        tech_count = int((a_grp["stage_rank"] >= STAGE_RANK["TECHNICAL"]).sum()) if reg_count else 0
        hr_count = int((a_grp["stage_rank"] >= STAGE_RANK["HR"]).sum()) if reg_count else 0
        offered_grp = a_grp[a_grp["highest_stage_reached"] == "OFFERED"] if reg_count else a_grp
        offered_count = int(len(offered_grp))
        avg_ctc = round(float(offered_grp["ctc_lpa"].mean()), 2) if offered_count > 0 else 0.0

        results.append(
            DepartmentConversionMetric(
                branch=branch_str,
                total_students=total_students,
                placed_students=placed_students,
                opted_out_students=opted_out_students,
                eligible_opportunities=eligible_opps,
                registered_count=reg_count,
                oa_count=oa_count,
                technical_count=tech_count,
                hr_count=hr_count,
                offered_count=offered_count,
                registration_rate_pct=_safe_pct(reg_count, eligible_opps),
                offer_conversion_pct=_safe_pct(offered_count, reg_count),
                placement_rate_pct=_safe_pct(placed_students, total_students),
                avg_offered_ctc_lpa=avg_ctc,
            )
        )

    results.sort(key=lambda m: (m.placement_rate_pct, m.offered_count, m.branch), reverse=True)
    return results
