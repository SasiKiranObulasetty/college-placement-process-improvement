# Functional Requirements Document (FRD)
## Project: College Placement Process Improvement

**Version:** 1.0  
**Backend Stack:** FastAPI, SQLite, pandas, Pydantic  
**Frontend Stack:** HTML5, CSS3, Vanilla JavaScript (served statically at `/`)

---

## 1. Functional Modules Overview

| Module ID | Module Name | Primary Endpoints |
|---|---|---|
| **FR-1** | Student & Drive Management | `GET/POST /api/students`, `GET/POST /api/drives`, `GET /api/students/{id}`, `GET /api/drives/{id}` |
| **FR-2** | Automated Eligibility Matcher | `GET /api/students/{id}/eligible-drives`, `GET /api/drives/{id}/eligible-students` |
| **FR-3** | Application & Stage Progression | `GET/POST /api/applications`, `PATCH /api/applications/{id}/stage` |
| **FR-4** | Funnel Analytics Engine | `GET /api/analytics/funnel` |
| **FR-5** | Bottleneck Latency Analyzer | `GET /api/analytics/bottlenecks` |
| **FR-6** | Department Conversion Analytics | `GET /api/analytics/departments` |
| **FR-7** | SLA & Deadline Alert Feed | `GET /api/alerts` |
| **FR-8** | Interactive Dashboard UI | `/` (`index.html`, `styles.css`, `app.js`) |

---

## 2. Detailed Functional Specifications

### FR-1: Student & Drive Registry
- **FR-1.1 Student Profile Fields:**
  - `student_id` (unique string, e.g., `STU-2026-001`)
  - `full_name` (non-empty string)
  - `branch` (uppercase branch code, e.g., `CSE`, `IT`, `ECE`, `EEE`, `MECH`, `CIVIL`, `AIDS`)
  - `graduation_year` (integer, e.g., `2026`)
  - `cgpa` (float, `0.0 <= cgpa <= 10.0`)
  - `active_backlogs` (integer, `>= 0`)
  - `tenth_pct`, `twelfth_pct` (float, `0.0 <= pct <= 100.0`)
  - `skills` (comma-separated string)
  - `placement_status` (`UNPLACED`, `PLACED`, `OPTED_OUT`)
- **FR-1.2 Placement Drive Fields:**
  - `drive_id` (unique string, e.g., `DRV-2026-001`)
  - `company_name`, `role_title` (non-empty strings)
  - `tier` (`Dream`, `Super Dream`, `Core`, `Mass`)
  - `ctc_lpa` (float, `> 0`)
  - `min_cgpa` (float, `0.0 <= min_cgpa <= 10.0`)
  - `max_backlogs` (integer, `>= 0`)
  - `allowed_branches` (non-empty list of branch codes)
  - `min_tenth_pct`, `min_twelfth_pct` (float, `0.0` to `100.0`)
  - `allow_already_placed` (boolean)
  - `registration_deadline` (ISO-8601 UTC timestamp)
  - `drive_status` (`OPEN`, `IN_PROGRESS`, `COMPLETED`, `CANCELLED`)
  - `stage_sla_days` (integer, `>= 1`)
- **FR-1.3 Validation & Errors:**
  - Invalid ranges (e.g., negative CGPA, CGPA > 10, negative backlogs, CTC <= 0, empty `allowed_branches`) MUST return HTTP `422 Unprocessable Entity`.
  - Duplicate `student_id` or `drive_id` MUST return HTTP `409 Conflict` or `400 Bad Request`.
  - Missing resource lookup MUST return HTTP `404 Not Found`.

### FR-2: Automated Eligibility Matcher
- **FR-2.1 Evaluation Rules:** Given a `(student, drive)` pair, the matcher evaluates:
  1. `student.cgpa >= drive.min_cgpa`
  2. `student.active_backlogs <= drive.max_backlogs`
  3. `student.branch in drive.allowed_branches`
  4. `student.tenth_pct >= drive.min_tenth_pct`
  5. `student.twelfth_pct >= drive.min_twelfth_pct`
  6. `student.placement_status != "OPTED_OUT"` and (`drive.allow_already_placed` or `student.placement_status != "PLACED"`)
- **FR-2.2 Output:** Returns `is_eligible` (boolean) and `failure_reasons` (list of human-readable failure descriptions).
- **FR-2.3 Student Tracker View:** `GET /api/students/{student_id}/eligible-drives` returns all drives annotated with `is_eligible`, `failure_reasons`, `already_applied`, `application_id`, `current_stage`, `outcome`, `hours_to_deadline`, and `can_register_now`.
- **FR-2.4 Drive Cohort View:** `GET /api/drives/{drive_id}/eligible-students` returns counts and lists of eligible vs. ineligible students with reasons.

### FR-3: Application Registration & Stage Progression
- **FR-3.1 Registration Gate (`POST /api/applications`):**
  - Verifies student and drive exist (`404` if missing).
  - Verifies drive is `OPEN` and `now <= registration_deadline` (`400` if closed/expired).
  - Runs Automated Eligibility Matcher (`400` with detailed reasons if ineligible).
  - Rejects duplicate `(student_id, drive_id)` registrations (`409 Conflict`).
  - Creates application at `current_stage = "REGISTERED"`, `highest_stage_reached = "REGISTERED"`, `outcome = "ACTIVE"`, and inserts an initial `stage_transitions` record.
- **FR-3.2 Stage Transitions (`PATCH /api/applications/{application_id}/stage`):**
  - Valid stages in order: `REGISTERED -> OA -> TECHNICAL -> HR -> OFFERED`, plus terminal `REJECTED` or `WITHDRAWN`.
  - Rejects transitions out of already-terminal applications (`OFFERED`, `REJECTED`, `WITHDRAWN`) with HTTP `400`.
  - Rejects backward or same-stage non-terminal transitions with HTTP `400`.
  - Closes the current open `stage_transitions` row with `exited_at` and computed `duration_days`, opens a new transition row for the target stage (if not terminal), updates `highest_stage_reached`, and if `to_stage == "OFFERED"`, updates `student.placement_status = "PLACED"`.

### FR-4: Funnel Analytics Engine
- **FR-4.1 Funnel Stages:** `Eligible -> Registered -> OA -> Technical -> HR -> Offered`.
- **FR-4.2 Conservation Rule:**
  - `Eligible`: count of `(student, drive)` pairs meeting drive eligibility criteria (plus any grandfathered applications if policy changed, though enforced at registration).
  - `Registered`: count of applications with `highest_stage_reached in {REGISTERED, OA, TECHNICAL, HR, OFFERED}`.
  - `OA`: count with `highest_stage_reached in {OA, TECHNICAL, HR, OFFERED}`.
  - `Technical`: count with `highest_stage_reached in {TECHNICAL, HR, OFFERED}`.
  - `HR`: count with `highest_stage_reached in {HR, OFFERED}`.
  - `Offered`: count with `highest_stage_reached == OFFERED`.
  - Invariant: `Eligible >= Registered >= OA >= Technical >= HR >= Offered >= 0`.
- **FR-4.3 Conversion Rates:**
  - Stage-to-stage conversion (`prev_stage_conv_pct`) and cumulative conversion from Eligible (`from_eligible_pct`) and from Registered (`from_registered_pct`).
  - Stage drop-off / still-in-stage breakdown (`dropped_or_waiting_count`).

### FR-5: Bottleneck Latency Analyzer
- Computes per-stage (`REGISTERED`, `OA`, `TECHNICAL`, `HR`) wait durations using `pandas` across both currently active applications (`reference_now - stage_entered_at`) and completed stage transitions (`duration_days`):
  - `active_count`, `completed_count`
  - `avg_wait_days`, `median_wait_days`, `p90_wait_days`, `max_wait_days`
  - `sla_breach_count`, `sla_breach_pct`
  - Identifies the primary bottleneck stage (`is_bottleneck = true`) based on highest SLA breach count / average wait days.
- Also provides per-drive bottleneck summaries.

### FR-6: Department Conversion Analytics
- Aggregates student, eligibility, funnel stage counts, offer count, placement rate (`placed_students / total_students * 100`), registration rate, offer conversion rate (`offered / registered * 100`), and average offered CTC by `branch` using `pandas`.

### FR-7: SLA & Deadline Alert Feed
- Evaluates current state against `reference_time` (default UTC now) to emit sorted alerts (`CRITICAL`, `HIGH`, `MEDIUM`):
  1. `REGISTRATION_DEADLINE_EXPIRED`: `drive_status == "OPEN"` and `deadline < now` (`CRITICAL`).
  2. `REGISTRATION_DEADLINE_URGENT`: `drive_status == "OPEN"`, `0 <= hours_to_deadline <= 48`, and `unregistered_eligible_count > 0` (`CRITICAL` if `<= 24h`, else `HIGH`).
  3. `STAGE_SLA_BREACH`: Active application with `days_in_stage > drive.stage_sla_days` (`CRITICAL` if `days_in_stage >= drive.stage_sla_days + 3` or `>= 2 * drive.stage_sla_days`, else `HIGH`).
  4. `STAGE_SLA_WARNING`: Active application with `0.75 * drive.stage_sla_days <= days_in_stage <= drive.stage_sla_days` (`MEDIUM`).

### FR-8: Web Frontend (`/`)
- Provides 3 integrated interactive views:
  1. **Placement Funnel KPI Dashboard:** Executive KPI cards, visual conversion funnel bar chart with stage-to-stage conversion %, drive/branch filters, and live SLA Alert Feed panel.
  2. **Student Eligible Drives Tracker:** Student selector, academic profile summary, filterable Eligible vs. Ineligible drives table showing exact failure reasons, deadline countdowns, one-click **Register** action, and stage advancement controls.
  3. **Bottleneck & Department Conversion Analytics:** Stage latency bar chart & table (avg/median/p90/max wait days, SLA breaches), per-drive bottleneck breakdown, Department Conversion comparison table, plus quick modals/forms to add a new Student or Drive.
